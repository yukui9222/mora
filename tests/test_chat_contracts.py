from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ChatContractsTest(unittest.TestCase):
    def test_vectorizer_indexes_local_faq_markdown(self):
        vectordb = (
            ROOT / "vectorizer/app/vectordb/vectordb.py"
        ).read_text()

        self.assertIn('PROJECT_ROOT / "faq_documents"', vectordb)
        self.assertIn('glob("*.md")', vectordb)
        self.assertIn('read_text(encoding="utf-8")', vectordb)
        self.assertNotIn(
            "storage.googleapis.com/benchmarks-artifacts/travel-db/swiss_faq.md",
            vectordb,
        )

    def test_web_chat_does_not_leak_internal_approval_marker(self):
        chat_service = (
            ROOT / "customer_support_chat/app/services/chat_service.py"
        ).read_text()

        self.assertNotIn("[User approval required", chat_service)

    def test_web_chat_does_not_display_ai_messages_that_call_tools(self):
        chat_service = (
            ROOT / "customer_support_chat/app/services/chat_service.py"
        ).read_text()

        self.assertIn("def _is_visible_ai_response", chat_service)
        self.assertIn("not _has_tool_calls(message)", chat_service)
        self.assertIn("elif _is_visible_ai_response(message):", chat_service)

    def test_web_chat_ignores_messages_that_existed_before_current_turn(self):
        chat_service = (
            ROOT / "customer_support_chat/app/services/chat_service.py"
        ).read_text()

        self.assertIn("initial_messages", chat_service)
        self.assertIn("printed_message_ids = {", chat_service)

    def test_hotel_assistant_must_refresh_dynamic_booking_status(self):
        hotel_assistant = (
            ROOT
            / "customer_support_chat/app/services/assistants/hotel_booking_assistant.py"
        ).read_text()

        from customer_support_chat.app.services.skills import SkillRegistry, SkillRuntime

        runtime = SkillRuntime(SkillRegistry(ROOT / "skills"))
        search = runtime.prepare("book_hotel", {"messages": [("user", "查询酒店空房")]})
        status = runtime.prepare("book_hotel", {"messages": [("user", "我的酒店预订状态")]})

        self.assertIn("Always call search_hotels", search["skill_context"])
        self.assertIn("Do not answer from previous hotel search results", search["skill_context"])
        self.assertIn("ALWAYS use fetch_user_hotel_bookings", status["skill_context"])
        self.assertIn("available_rooms", hotel_assistant)
        self.assertIn("fetch_user_hotel_bookings", hotel_assistant)
        self.assertIn("booking_id, not hotel_id", hotel_assistant)

    def test_car_assistant_books_rental_when_booking_request_includes_dates(self):
        from customer_support_chat.app.services.skills import SkillRegistry, SkillRuntime

        runtime = SkillRuntime(SkillRegistry(ROOT / "skills"))
        car_assistant = runtime.prepare("book_car_rental", {
            "messages": [("user", "预订租车，2030-01-10 到 2030-01-12")],
        })["skill_context"]

        self.assertIn("If the user asks to book", car_assistant)
        self.assertIn("use book_car_rental", car_assistant)
        self.assertIn("Do not use update_car_rental by itself", car_assistant)

    def test_web_approval_resumes_original_tool_node_with_config(self):
        chat_service = (
            ROOT / "customer_support_chat/app/services/chat_service.py"
        ).read_text()

        self.assertIn("multi_agentic_graph.astream(graph_input, config", chat_service)
        self.assertIn("await _stream_graph(session_data, None, config)", chat_service)
        self.assertIn('as_node=pending["node"]', chat_service)
        self.assertNotIn("Action requires user approval. Please wait for user decision.", chat_service)


if __name__ == "__main__":
    unittest.main()
