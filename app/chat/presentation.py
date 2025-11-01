import logging
from typing import Any, Callable, Coroutine

from fastapi import WebSocketDisconnect
from pydantic import ValidationError

from app.chat.enums import StreamEventType
from app.chat.schemas import WebSocketMessage
from app.chat.services import ChatService
from app.commons.websockets import WebSocketConnectionManager
from app.core.templating import templates

logger = logging.getLogger(__name__)

Handler = Callable[[Any], Coroutine[Any, Any, None]]


class WebSocketOrchestrator:
    def __init__(
        self,
        chat_service: ChatService,
        ws_manager: WebSocketConnectionManager,
    ):
        self.chat_service = chat_service
        self.ws_manager = ws_manager
        self.event_handlers: dict[StreamEventType, Handler] = {
            StreamEventType.USER_MESSAGE: self._render_user_message,
            StreamEventType.AI_MESSAGE_CHUNK: self._render_ai_message_chunk,
        }

    async def _process_chunk(self, chunk: dict):
        event_type = chunk["type"]
        event_data = chunk["data"]
        handler = self.event_handlers.get(event_type)
        if not handler:
            raise ValueError(f"Unknown event type: {chunk['type']}")
        await handler(event_data)

    async def handle_connection(self):
        logger.info("WebSocket connection established.")
        try:
            while True:
                data = await self.ws_manager.receive_json()
                logger.info("Received JSON data from client.")

                try:
                    message = WebSocketMessage(**data)
                except ValidationError as e:
                    logger.error(f"WebSocket validation error: {e}", exc_info=True)
                    continue

                stream = self.chat_service.stream_chat_response(content=message.message)

                async for chunk in stream:
                    await self._process_chunk(chunk)

        except WebSocketDisconnect:
            logger.info("Client disconnected. Connection handled gracefully.")
        except Exception as e:
            logger.error(f"An error occurred in WebSocket: {e}", exc_info=True)
            await self._render_error(str(e))

    async def _render_user_message(self, message: str):
        template = templates.get_template("chat/partials/user_message.html").render({"message": message})
        await self.ws_manager.send_html(template)

    async def _render_ai_message_chunk(self, chunk: str):
        # This will be expanded to handle proper streaming into a container
        # For now, it sends a complete bubble per chunk for demonstration.
        template = templates.get_template("chat/partials/ai_message.html").render({"message": chunk})
        await self.ws_manager.send_html(template)

    async def _render_error(self, error_message: str):
        template = templates.get_template("chat/partials/error_message.html").render(
            {"message": error_message}
        )
        await self.ws_manager.send_html(template)
