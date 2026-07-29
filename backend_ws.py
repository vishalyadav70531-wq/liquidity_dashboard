from fastapi.responses import HTMLResponse
"""
backend_ws.py
FastAPI WebSocket backend.
Reads the pre-formatted 5-sec rolling mean UI payload directly from Redis and streams it to the dashboard.
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import asyncio
import json
import logging
import redis
import settings

logger = logging.getLogger("backend_ws")
logging.basicConfig(level=logging.INFO)

# Connect to Redis
r = redis.Redis(
    host=settings.REDIS_HOST,
    port=settings.REDIS_PORT,
    db=settings.REDIS_DB,
    decode_responses=True
)

class ConnectionManager:
    def __init__(self):
        self.client_subscriptions: dict[WebSocket, str] = {}

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        default_inst = settings.INSTRUMENTS[0].name if settings.INSTRUMENTS else "CRUDEOIL"
        self.client_subscriptions[websocket] = default_inst.upper()
        logger.info(f"Client connected. Default subscription: {default_inst.upper()}")

    def disconnect(self, websocket: WebSocket):
        if websocket in self.client_subscriptions:
            del self.client_subscriptions[websocket]

    def set_instrument(self, websocket: WebSocket, instrument_name: str):
        cleaned_name = instrument_name.strip().upper()
        self.client_subscriptions[websocket] = cleaned_name
        logger.info(f"Client switched instrument subscription to: {cleaned_name}")

    async def broadcast_updates(self):
        while True:
            for websocket, selected_instrument in list(self.client_subscriptions.items()):
                # Per-client try/except: one dead/failing socket must not stop
                # the loop from reaching the other connected clients this cycle.
                try:
                    # Read the pre-formatted UI JSON directly from Redis
                    ui_payload_str = r.get(f"ui_state:{selected_instrument}")

                    if not ui_payload_str:
                        logger.warning(f"No data found in Redis for key: ui_state:{selected_instrument}")
                        continue

                    await websocket.send_text(ui_payload_str)

                except Exception as e:
                    logger.error(f"Error sending update to a client (instrument={selected_instrument}): {e}")
                    self.disconnect(websocket)

            await asyncio.sleep(1.0)

manager = ConnectionManager()

@asynccontextmanager
async def lifespan(app: FastAPI):
    asyncio.create_task(manager.broadcast_updates())
    yield

app = FastAPI(title="MCX Liquidity Live WebSocket Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.websocket("/ws/liquidity-matrix")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            message = await websocket.receive_text()
            data = json.loads(message)
            if data.get("action") == "change_instrument":
                manager.set_instrument(websocket, data.get("instrument"))
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        manager.disconnect(websocket)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend_ws:app", host="0.0.0.0", port=8000, reload=True)
@app.get("/")
def serve_dashboard():
    with open("Option Chain Liquidity Matrix.dc.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read(), status_code=200)

from fastapi.responses import FileResponse
@app.get("/support.js")
def serve_js():
    return FileResponse("support.js")
