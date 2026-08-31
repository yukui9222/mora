from langchain.text_splitter import RecursiveCharacterTextSplitter

def recursive_character_splitting(text, chunk_size=300, chunk_overlap=20):
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=len,
        separators=["\n\n", "\n", " ", ""]
    )
    
    chunks = text_splitter.split_text(text)
    return chunks


def split_text_for_embedding(text, chunk_size=1900, chunk_overlap=100):
    """Split text into overlapping embedding chunks without truncating it."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError("chunk_overlap must be non-negative and smaller than chunk_size")

    chunks = [
        chunk.strip()
        for chunk in recursive_character_splitting(
            text,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        if chunk.strip()
    ]
    oversized_chunks = [len(chunk) for chunk in chunks if len(chunk) > chunk_size]
    if oversized_chunks:
        raise RuntimeError(
            f"Text splitter produced chunks larger than {chunk_size}: "
            f"{oversized_chunks}"
        )

    return chunks
