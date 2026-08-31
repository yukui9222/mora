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
        self.assertGreaterEqual(
            chat_service.count("_is_visible_ai_response(message)"),
            3,
        )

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

        self.assertIn("Always call search_hotels", hotel_assistant)
        self.assertIn("Do not answer from previous hotel search results", hotel_assistant)
        self.assertIn("room_capacity > 0", hotel_assistant)
        self.assertIn("rooms currently remaining for booking", hotel_assistant)

    def test_car_assistant_books_rental_when_booking_request_includes_dates(self):
        car_assistant = (
            ROOT
            / "customer_support_chat/app/services/assistants/car_rental_assistant.py"
        ).read_text()

        self.assertIn("If the user asks to book", car_assistant)
        self.assertIn("use book_car_rental", car_assistant)
        self.assertIn("Do not use update_car_rental by itself", car_assistant)

    def test_web_approval_passes_runnable_config_to_flight_tools(self):
        chat_service = (
            ROOT / "customer_support_chat/app/services/chat_service.py"
        ).read_text()

        self.assertIn(
            "update_ticket_to_new_flight.ainvoke(tool_args, config=langgraph_config)",
            chat_service,
        )
        self.assertIn(
            "cancel_ticket.ainvoke(tool_args, config=langgraph_config)",
            chat_service,
        )
        self.assertNotIn(
            'update_ticket_to_new_flight.ainvoke({**tool_args, "config": langgraph_config})',
            chat_service,
        )
        self.assertNotIn(
            'cancel_ticket.ainvoke({**tool_args, "config": langgraph_config})',
            chat_service,
        )


if __name__ == "__main__":
    unittest.main()
