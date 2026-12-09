import os
import sqlite3
import uuid
import re
import requests
from tqdm import tqdm
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PayloadSchemaType, VectorParams, PointStruct
from vectorizer.app.core.settings import get_settings
from vectorizer.app.core.logger import logger
from .chunkenizer import recursive_character_splitting, split_text_for_embedding
from vectorizer.app.embeddings.embedding_generator import generate_embedding
import asyncio
import aiohttp
from tqdm.asyncio import tqdm_asyncio
from more_itertools import chunked
import time
from pathlib import Path
from threading import Lock
from .faq_index import build_faq_parent_child_documents

settings = get_settings()
PROJECT_ROOT = Path(__file__).resolve().parents[3]

CHINA_AIRPORT_LABELS = {
    "PEK": "北京首都国际机场",
    "SHA": "上海虹桥国际机场",
    "CAN": "广州白云国际机场",
    "SZX": "深圳宝安国际机场",
    "TFU": "成都天府国际机场",
    "XIY": "西安咸阳国际机场",
    "HGH": "杭州萧山国际机场",
    "CKG": "重庆江北国际机场",
}

STABLE_PAYLOAD_FIELDS = {
    "flights_collection": (
        "flight_id",
        "flight_no",
        "departure_airport",
        "arrival_airport",
    ),
    "hotels_collection": (
        "id",
        "name",
        "location",
        "price_tier",
        "description",
    ),
    "car_rentals_collection": (
        "id",
        "name",
        "location",
        "price_tier",
    ),
    "excursions_collection": (
        "id",
        "name",
        "location",
        "keywords",
        "details",
    ),
}

class VectorDB:
    def __init__(self, table_name, collection_name, create_collection=False):
        self.table_name = table_name
        self.collection_name = collection_name
        self._faq_hybrid_retriever = None
        self._client = None
        self._client_lock = Lock()
        if create_collection:
            self.connect_to_qdrant()
            self.create_or_clear_collection()

    @property
    def client(self):
        """Connect on first use so an unavailable index does not prevent startup."""
        if self._client is None:
            with self._client_lock:
                if self._client is None:
                    self.connect_to_qdrant()
        return self._client

    def connect_to_qdrant(self):
        # Use API key if provided (for cloud Qdrant), otherwise connect without it (for local)
        logger.info(f"🔗 Connecting to Qdrant...")
        logger.info(f"🌐 URL: {settings.QDRANT_URL}")
        logger.info(f"🔑 API Key: {'configured' if settings.QDRANT_KEY else 'None'}")
        
        client = None
        try:
            if settings.QDRANT_KEY:
                logger.info("🔐 Using API key authentication")
                client = QdrantClient(
                    url=settings.QDRANT_URL, 
                    api_key=settings.QDRANT_KEY,
                    timeout=60  # Increase timeout to 60 seconds
                )
            else:
                logger.info("🔓 No API key - connecting without authentication")
                client = QdrantClient(url=settings.QDRANT_URL, timeout=60)
            
            # Test the connection
            logger.info("🧪 Testing connection by getting collections...")
            collections = client.get_collections()
            logger.info(f"✅ Connected to Qdrant successfully! Found {len(collections.collections)} existing collections:")
            
            for collection in collections.collections:
                logger.info(f"  📁 {collection.name}")
            self._client = client
                
        except Exception as e:
            if client is not None:
                client.close()
            logger.error(f"❌ Failed to connect to Qdrant at {settings.QDRANT_URL}: {type(e).__name__}: {str(e)}")
            raise

    def create_or_clear_collection(self):
        max_retries = 3
        retry_delay = 5
        
        # Determine embedding dimensions
        embedding_size = self.get_embedding_dimensions()
        
        for attempt in range(max_retries):
            try:
                # Check if collection exists
                exists = self.client.collection_exists(self.collection_name)
                
                if exists:
                    # Check if we should recreate based on environment variable
                    should_recreate = settings.RECREATE_COLLECTIONS
                    if isinstance(should_recreate, str):
                        should_recreate = should_recreate.lower() == "true"
                    
                    if should_recreate:
                        logger.info(f"Collection {self.collection_name} already exists. Recreating it.")
                        self.client.delete_collection(collection_name=self.collection_name)
                        # Wait a bit after deletion
                        import time
                        time.sleep(2)
                    else:
                        logger.info(f"Collection {self.collection_name} already exists. Skipping recreation.")
                        self.create_required_payload_indexes()
                        return
                
                # Create new collection with dynamic embedding size
                self.client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(size=embedding_size, distance=Distance.COSINE)
                )
                self.create_required_payload_indexes()
                logger.info(f"Successfully created collection: {self.collection_name} with embedding size: {embedding_size}")
                return
                
            except Exception as e:
                if attempt < max_retries - 1:
                    logger.warning(f"Attempt {attempt + 1}/{max_retries} failed to create collection: {str(e)}")
                    logger.info(f"Retrying in {retry_delay} seconds...")
                    import time
                    time.sleep(retry_delay)
                else:
                    logger.error(f"Failed to create collection after {max_retries} attempts: {str(e)}")
                    raise

    def create_required_payload_indexes(self):
        """Create payload indexes required by server-side retrieval filters."""
        if self.collection_name != "faq_collection":
            return
        self.client.create_payload_index(
            collection_name=self.collection_name,
            field_name="type",
            field_schema=PayloadSchemaType.KEYWORD,
            wait=True,
        )
        logger.info("Ensured keyword payload index faq_collection.type")
                    
    def get_embedding_dimensions(self):
        """Determine the embedding dimensions based on the model being used"""
        try:
            if settings.USE_LOCAL_EMBEDDINGS:
                # For local embeddings, get the dimension from the model
                from vectorizer.app.embeddings.local_embedding_generator import get_local_model
                model = get_local_model()
                embedding_size = model.get_sentence_embedding_dimension()
                logger.info(f"Using local embedding model with {embedding_size} dimensions")
                return embedding_size
            else:
                # Probe actual embedding dimension from the configured API model
                sample = generate_embedding("dimension probe")
                embedding_size = len(sample)
                logger.info(f"Detected API embedding model ({settings.EMBEDDING_MODEL}) dimension: {embedding_size}")
                return embedding_size
        except Exception as e:
            logger.warning(f"Could not determine embedding dimensions: {str(e)}")
            logger.info("Defaulting to 1536 dimensions")
            return 1536

    def format_content(self, data, collection_name):
        # Only stable, semantic attributes belong in embedding content. Dynamic
        # availability, dates, inventory and status are read from SQLite later.
        if collection_name == 'car_rentals_collection':
            return (
                f"Car rental company {data['name']} is located in "
                f"{data['location']} and is categorized as "
                f"{data['price_tier']} tier."
            )

        elif collection_name == 'excursions_collection':
            return (
                f"Excursion: {data['name']} at {data['location']}. "
                f"Additional details: {data['details']}. "
                f"Keywords: {data['keywords']}."
            )

        elif collection_name == 'flights_collection':
            departure_code = data['departure_airport']
            arrival_code = data['arrival_airport']
            departure = f"{CHINA_AIRPORT_LABELS.get(departure_code, departure_code)} ({departure_code})"
            arrival = f"{CHINA_AIRPORT_LABELS.get(arrival_code, arrival_code)} ({arrival_code})"
            return (
                f"Flight {data['flight_no']} operates from {departure} "
                f"to {arrival}."
            )

        elif collection_name == 'hotels_collection':
            return (
                f"Hotel {data['name']} located in {data['location']} is "
                f"categorized as {data['price_tier']} tier. "
                f"Description: {data['description']}"
            )

        elif collection_name == 'faq_collection':
            return data['page_content']  # Return the page content directly for FAQ
        else:
            return str(data)

    def stable_payload_metadata(self, data):
        """Return the stable SQLite fields allowed in the Qdrant payload."""
        fields = STABLE_PAYLOAD_FIELDS.get(self.collection_name)
        if fields is None:
            raise ValueError(
                f"No stable payload field whitelist for {self.collection_name}"
            )
        return {field: data[field] for field in fields}

    async def generate_embedding_async(self, content, session):
        max_retries = 5
        base_delay = 1
        
        # Fix base URL construction for embedding API
        base_url = settings.EMBEDDING_BASE_URL
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]  # Remove /v1 from the end
        embedding_url = f"{base_url}/v1/embeddings"
        
        model = settings.EMBEDDING_MODEL
        
        logger.info(f"Using embedding URL: {embedding_url}")
        logger.info(f"Using model: {model}")
        logger.info(f"Content length: {len(content)} characters")
        
        for attempt in range(max_retries):
            try:
                logger.info(f"Attempt {attempt + 1}/{max_retries} - Making embedding request...")
                
                headers = {"Authorization": f"Bearer {settings.EMBEDDING_API_KEY}"}
                payload = {"model": model, "input": content}
                
                async with session.post(
                    embedding_url,
                    headers=headers,
                    json=payload,
                    timeout=60  # Add explicit timeout
                ) as response:
                    logger.info(f"Response status: {response.status}")
                    
                    if response.status != 200:
                        error_text = await response.text()
                        logger.error(f"HTTP Error {response.status}: {error_text}")
                        raise Exception(f"HTTP {response.status}: {error_text}")
                    
                    result = await response.json()
                    
                    if "data" in result and len(result["data"]) > 0:
                        embedding = result["data"][0]["embedding"]
                        logger.info(f"Successfully generated embedding with {len(embedding)} dimensions")
                        return embedding
                    else:
                        logger.error(f"Unexpected API response structure: {result}")
                        raise ValueError(f"Unexpected API response: {result}")
                        
            except Exception as e:
                logger.error(f"Error in attempt {attempt + 1}: {type(e).__name__}: {str(e)}")
                
                if attempt == max_retries - 1:
                    logger.error(f"Failed to generate embedding after {max_retries} attempts")
                    raise
                    
                delay = base_delay * (2 ** attempt)
                logger.warning(f"Retrying in {delay} seconds...")
                await asyncio.sleep(delay)

    async def process_chunk(self, chunk, metadata, session, point_id=None):
        # All callers must split oversized content before requesting an embedding.
        # Failing here is preferable to silently dropping knowledge-base content.
        max_length = 2048
        original_length = len(chunk)
        
        if original_length > max_length:
            raise ValueError(
                f"Content is {original_length} chars, exceeding the {max_length}-char "
                "embedding limit. Split it into overlapping chunks before processing."
            )
        
        if len(chunk.strip()) == 0:
            logger.warning("Empty content after processing, skipping...")
            return None
            
        final_length = len(chunk)
        if final_length != original_length:
            logger.debug(f"Text length adjusted: {original_length} -> {final_length} chars")
            
        try:
            embedding = await self.generate_embedding_async(chunk, session)
            return PointStruct(
                id=point_id or str(uuid.uuid4()),
                vector=embedding,
                payload={
                    "content": chunk,
                    "original_length": original_length,
                    "final_length": final_length,
                    **metadata
                }
            )
        except Exception as e:
            logger.error(f"Failed to process chunk (length: {final_length}): {str(e)}")
            raise

    async def create_embeddings_async(self):
        # Test OpenAI connection first
        logger.info("🔍 Running preliminary checks...")
        
        if not await self.test_openai_connection():
            raise Exception("OpenAI API connection test failed. Cannot proceed with embedding generation.")
        
        logger.info("🚀 All checks passed! Proceeding with embedding generation...")
        
        if self.table_name == "faq":
            await self.index_faq_docs()
        else:
            await self.index_regular_docs()

    async def index_regular_docs(self):
        logger.info(f"📊 Processing regular collection: {self.collection_name} from table: {self.table_name}")
        
        try:
            # Check if database file exists
            if not os.path.exists(settings.SQLITE_DB_PATH):
                logger.warning(f"⚠️ SQLite database file not found: {settings.SQLITE_DB_PATH}")
                logger.info(f"💡 Skipping collection {self.collection_name}. Create the database file to enable this collection.")
                return
                
            db_connection = sqlite3.connect(settings.SQLITE_DB_PATH)
            cursor = db_connection.cursor()
            
            # Check if table exists
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (self.table_name,))
            table_exists = cursor.fetchone() is not None
            
            if not table_exists:
                logger.warning(f"⚠️ Table '{self.table_name}' does not exist in database.")
                logger.info(f"💡 Skipping collection {self.collection_name}. Create table '{self.table_name}' to enable this collection.")
                db_connection.close()
                return
            
            # Get table data
            cursor.execute(f"SELECT * FROM {self.table_name}")
            rows = cursor.fetchall()
            column_names = [column[0] for column in cursor.description]
            db_connection.close()
            
            if not rows:
                logger.warning(f"⚠️ No data found in table {self.table_name}.")
                logger.info(f"💡 Skipping collection {self.collection_name}. Add data to table '{self.table_name}' to enable this collection.")
                return
                
            logger.info(f"📋 Found {len(rows)} records in table {self.table_name}")
            
        except Exception as e:
            logger.error(f"❌ Database error for table {self.table_name}: {str(e)}")
            logger.info(f"💡 Skipping collection {self.collection_name} due to database error.")
            return

        # Convert rows to dictionaries and process content
        data = [dict(zip(column_names, row)) for row in rows]
        
        # Process each item with the same text length validation as FAQ
        processed_chunks = []
        chunk_metadata = []  # Store metadata for each chunk
        max_chunk_size = 1900  # Conservative buffer to ensure no chunk exceeds 2048
        
        for i, item in enumerate(data):
            try:
                # Format the content using the existing format_content method
                content = self.format_content(item, self.collection_name)
                stable_metadata = self.stable_payload_metadata(item)
                logger.debug(f"Item {i+1}: formatted content length = {len(content)} chars")
                
                if len(content) <= max_chunk_size:
                    processed_chunks.append(content)
                    chunk_metadata.append(stable_metadata)
                else:
                    # Apply the same intelligent splitting as FAQ
                    logger.debug(f"Content too long ({len(content)} chars), applying smart splitting...")
                    
                    # Split by paragraphs first
                    paragraphs = [p.strip() for p in content.split('\n\n') if p.strip()]
                    
                    current_chunk = ""
                    for paragraph in paragraphs:
                        if len(current_chunk) + len(paragraph) + 2 > max_chunk_size:
                            if current_chunk:
                                processed_chunks.append(current_chunk.strip())
                                chunk_metadata.append(stable_metadata)
                                current_chunk = paragraph
                            else:
                                # Single paragraph too long, split by sentences
                                sentences = [s.strip() for s in re.split(r'[.!?]+', paragraph) if s.strip()]
                                for sentence in sentences:
                                    if not sentence.endswith(('.', '!', '?')):
                                        sentence += '.'
                                        
                                    if len(current_chunk) + len(sentence) + 1 > max_chunk_size:
                                        if current_chunk:
                                            processed_chunks.append(current_chunk.strip())
                                            chunk_metadata.append(stable_metadata)
                                            current_chunk = sentence
                                        else:
                                            # Single sentence too long, truncate
                                            processed_chunks.append(sentence[:max_chunk_size])
                                            chunk_metadata.append(stable_metadata)
                                    else:
                                        current_chunk = current_chunk + " " + sentence if current_chunk else sentence
                        else:
                            current_chunk = current_chunk + "\n\n" + paragraph if current_chunk else paragraph
                    
                    # Add final chunk
                    if current_chunk:
                        processed_chunks.append(current_chunk.strip())
                        chunk_metadata.append(stable_metadata)
                        
            except Exception as e:
                logger.error(f"❌ Error processing item {i+1}: {str(e)}")
                continue
        
        # Apply additional recursive splitting if needed, preserving metadata
        final_chunks = []
        final_metadata = []
        
        for chunk, metadata in zip(processed_chunks, chunk_metadata):
            if chunk.strip():
                split_chunks = recursive_character_splitting(chunk, chunk_size=1800, chunk_overlap=20)
                valid_split_chunks = [c for c in split_chunks if c.strip()]
                final_chunks.extend(valid_split_chunks)
                # Each split chunk gets the same metadata as the original chunk
                final_metadata.extend([metadata] * len(valid_split_chunks))
        
        if not final_chunks:
            logger.warning(f"⚠️ No valid chunks generated for {self.collection_name}")
            return
            
        # Validate all chunks are within limit
        oversized_chunks = [i for i, chunk in enumerate(final_chunks) if len(chunk) > 2048]
        if oversized_chunks:
            logger.warning(f"⚠️ Found {len(oversized_chunks)} chunks exceeding 2048 chars, applying emergency truncation...")
            for i in oversized_chunks:
                original_length = len(final_chunks[i])
                final_chunks[i] = final_chunks[i][:2000]
                logger.warning(f"  Chunk {i}: truncated from {original_length} to {len(final_chunks[i])} chars")
        
        logger.info(f"📋 Generated {len(final_chunks)} valid chunks for {self.collection_name}")

        # Process chunks in batches with the same async processing as FAQ
        batch_size = 50  # Smaller batches for better error handling
        delay = 1  # Delay in seconds between batches
        total_indexed = 0

        async with aiohttp.ClientSession() as session:
            for i in range(0, len(final_chunks), batch_size):
                batch = final_chunks[i:i+batch_size]
                batch_original_metadata = final_metadata[i:i+batch_size]
                logger.info(f"🔄 Processing batch {i//batch_size + 1}/{(len(final_chunks) + batch_size - 1)//batch_size} ({len(batch)} chunks)")
                
                # Store only the collection's explicitly whitelisted stable fields.
                batch_metadata = []
                for j, original_meta in enumerate(batch_original_metadata):
                    combined_metadata = {
                        "type": self.table_name, 
                        "batch": i//batch_size + 1,
                        **original_meta,
                    }
                    batch_metadata.append(combined_metadata)
                
                tasks = [self.process_chunk(chunk, metadata, session) for chunk, metadata in zip(batch, batch_metadata)]
                
                points = []
                for task in tqdm_asyncio.as_completed(tasks, desc=f"Generating embeddings for {self.collection_name} (batch {i//batch_size + 1})", total=len(tasks)):
                    try:
                        point = await task
                        if point is not None:
                            points.append(point)
                    except Exception as e:
                        logger.error(f"❌ Error processing chunk: {str(e)}")

                if points:
                    try:
                        self.client.upsert(
                            collection_name=self.collection_name,
                            points=points
                        )
                        logger.info(f"💾 Indexed {len(points)} documents into {self.collection_name} (batch {i//batch_size + 1})")
                        total_indexed += len(points)
                    except Exception as e:
                        logger.error(f"❌ Error upserting batch to Qdrant: {str(e)}")

                # Delay between batches to avoid rate limits
                if i + batch_size < len(final_chunks):
                    logger.debug(f"⏳ Waiting {delay} seconds before next batch...")
                    await asyncio.sleep(delay)

        logger.info(f"✅ Finished indexing {self.collection_name}. Total documents indexed: {total_indexed}")

    async def index_faq_docs(self):
        """Index static FAQ/policy files as small children linked to parents."""
        local_faq_dir = PROJECT_ROOT / "faq_documents"
        local_markdown_files = sorted(local_faq_dir.glob("*.md"))
        if not local_markdown_files:
            raise FileNotFoundError(
                f"No Markdown FAQ documents found in {local_faq_dir}"
            )

        local_sources = []
        for markdown_file in local_markdown_files:
            content = markdown_file.read_text(encoding="utf-8").strip()
            if content:
                local_sources.append(
                    (str(markdown_file.relative_to(PROJECT_ROOT)), content)
                )

        if not local_sources:
            raise ValueError(
                f"All Markdown FAQ documents in {local_faq_dir} are empty"
            )

        logger.info(
            f"📚 Loaded {len(local_sources)} local Markdown FAQ documents "
            f"from {local_faq_dir}: "
            f"{[path.name for path in local_markdown_files]}"
        )

        child_documents = build_faq_parent_child_documents(local_sources)
        if not child_documents:
            raise ValueError("FAQ parent/child chunking produced no documents")

        parent_count = len({doc["parent_id"] for doc in child_documents})
        logger.info(
            f"📋 Built {parent_count} FAQ parent documents and "
            f"{len(child_documents)} child documents"
        )
        logger.info(
            f"🤖 Starting embedding generation for {len(child_documents)} "
            "FAQ child documents..."
        )
        
        async with aiohttp.ClientSession() as session:
            tasks = []
            for document in child_documents:
                metadata = {
                    key: value
                    for key, value in document.items()
                    if key not in {"id", "content"}
                }
                tasks.append(
                    self.process_chunk(
                        document["content"],
                        metadata,
                        session,
                        point_id=document["id"],
                    )
                )

            try:
                points = await tqdm_asyncio.gather(
                    *tasks,
                    desc="Generating embeddings for FAQ child documents",
                )
                logger.info(f"✅ Successfully generated {len([p for p in points if p is not None])} embeddings")
            except Exception as e:
                logger.error(f"💥 Error during embedding generation: {str(e)}")
                raise

        if points:
            logger.info(f"📁 Upserting {len(points)} points to Qdrant collection: {self.collection_name}")
            
            try:
                for batch in chunked(points, 100):  # Adjust batch size as needed
                    non_null_batch = [p for p in batch if p is not None]
                    if non_null_batch:
                        logger.info(f"📎 Upserting batch of {len(non_null_batch)} points...")
                        self.client.upsert(
                            collection_name=self.collection_name,
                            points=non_null_batch
                        )
                        
                logger.info(f"✅ Successfully indexed {len([p for p in points if p is not None])} FAQ documents into {self.collection_name}.")
            except Exception as e:
                logger.error(f"💥 Error upserting to Qdrant: {str(e)}")
                raise
        else:
            logger.warning("⚠️ No FAQ documents were successfully embedded and indexed.")

    def create_embeddings(self):
        asyncio.run(self.create_embeddings_async())

    async def test_openai_connection(self):
        """Test the OpenAI API connection with a simple embedding request"""
        logger.info("Testing OpenAI API connection...")
        
        # Fix base URL construction for embedding API
        base_url = settings.EMBEDDING_BASE_URL
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]  # Remove /v1 from the end
        embedding_url = f"{base_url}/v1/embeddings"
        
        logger.info(f"Base URL: {base_url}")
        logger.info(f"Embedding URL: {embedding_url}")
        
        test_content = "Hello, this is a test."
        
        # First try to get available models
        logger.info("Checking available models...")
        available_models = await self.get_available_models()
        
        # Primary models to test (configured model first)
        primary_models = [
            settings.EMBEDDING_MODEL,
            "text-embedding-v4",
            "text-embedding-3-small",
            "text-embedding-3-large",
            "text-embedding-ada-002"
        ]
        
        # Additional fallback models for api2d.net and other providers
        fallback_models = [
            "embedding-ada-002",  # Some APIs use this format
            "text-embedding-v1",
            "embedding-v1",
            "ada",  # Some providers use short names
            "davinci"
        ]
        
        # Combine models to try (configured model first)
        models_to_try = []
        for model in primary_models:
            if model and model not in models_to_try:
                models_to_try.append(model)

        if available_models:
            for model in available_models:
                if model not in models_to_try:
                    models_to_try.append(model)
                
        # Add fallback models
        for model in fallback_models:
            if model not in models_to_try:
                models_to_try.append(model)
        
        logger.info(f"Testing {len(models_to_try)} models: {models_to_try[:8]}...")  # Show first 8
        
        for i, model in enumerate(models_to_try):
            try:
                logger.info(f"[{i+1}/{len(models_to_try)}] Testing model: {model}")
                async with aiohttp.ClientSession() as session:
                    async with session.post(
                        embedding_url,
                        headers={"Authorization": f"Bearer {settings.EMBEDDING_API_KEY}"},
                        json={"model": model, "input": test_content},
                        timeout=30
                    ) as response:
                        logger.info(f"Response status for {model}: {response.status}")
                        
                        if response.status == 200:
                            result = await response.json()
                            if "data" in result and len(result["data"]) > 0:
                                embedding = result["data"][0]["embedding"]
                                logger.info(f"SUCCESS! Model {model} works! Embedding size: {len(embedding)}")
                                # Store the working model for later use
                                self.working_model = model
                                return True
                        
                        error_text = await response.text()
                        logger.warning(f"Model {model} failed: HTTP {response.status} - {error_text[:100]}...")
                        
            except Exception as e:
                logger.warning(f"Error testing model {model}: {type(e).__name__}: {str(e)}")
                continue
        
        logger.error(f"All {len(models_to_try)} embedding models failed. The API may not support embeddings.")
        logger.error("Consider using a different API provider or local embedding model.")
        return False

    async def get_available_models(self):
        """Get list of available models from the API"""
        base_url = settings.EMBEDDING_BASE_URL
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]
        models_url = f"{base_url}/v1/models"
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    models_url,
                    headers={"Authorization": f"Bearer {settings.EMBEDDING_API_KEY}"},
                    timeout=30
                ) as response:
                    if response.status == 200:
                        result = await response.json()
                        if "data" in result:
                            models = [model["id"] for model in result["data"]]
                            embedding_models = [m for m in models if "embedding" in m.lower()]
                            logger.info(f"Available embedding models: {embedding_models}")
                            return embedding_models
                    
                    error_text = await response.text()
                    logger.warning(f"Could not get models list: HTTP {response.status} - {error_text}")
                    return []
        except Exception as e:
            logger.warning(f"Error getting models list: {str(e)}")
            return []

    def search(self, query, limit=2, with_payload=True):
        query_vector = generate_embedding(query)
        search_result = self.client.search(
            collection_name=self.collection_name,
            query_vector=query_vector,
            limit=limit,
            with_payload=with_payload
        )
        return search_result

    def search_faq_hybrid(
        self,
        query,
        limit=2,
        dense_limit=12,
        bm25_limit=12,
        rrf_k=60,
    ):
        """Run FAQ-only Dense/BM25 retrieval and return parent contexts."""
        if self.table_name != "faq" or self.collection_name != "faq_collection":
            raise ValueError("Hybrid parent/child retrieval is only available for FAQ")

        from .faq_retriever import FAQHybridRetriever

        if self._faq_hybrid_retriever is None:
            self._faq_hybrid_retriever = FAQHybridRetriever(
                client=self.client,
                collection_name=self.collection_name,
                embedding_function=generate_embedding,
            )
        return self._faq_hybrid_retriever.search(
            query,
            limit=limit,
            dense_limit=dense_limit,
            bm25_limit=bm25_limit,
            rrf_k=rrf_k,
        )

if __name__ == "__main__":
    vectordb = VectorDB("example_table", "example_collection")
    vectordb.create_embeddings()
