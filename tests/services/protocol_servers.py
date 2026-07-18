#!/usr/bin/env python3
"""統合テスト用のgRPC health/reflectionサーバーとWebSocket echoサーバー。"""
import asyncio
from concurrent import futures
import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection
import websockets

def start_grpc():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    service = health.HealthServicer()
    service.set("", health_pb2.HealthCheckResponse.SERVING)
    health_pb2_grpc.add_HealthServicer_to_server(service, server)
    names = (health.SERVICE_NAME, reflection.SERVICE_NAME)
    reflection.enable_server_reflection(names, server)
    server.add_insecure_port("0.0.0.0:50051")
    server.start()
    return server

async def echo(websocket):
    async for message in websocket:
        await websocket.send("echo:" + message)

async def main():
    grpc_server = start_grpc()
    async with websockets.serve(echo, "0.0.0.0", 8765):
        print("protocol servers ready", flush=True)
        try:
            await asyncio.Future()
        finally:
            grpc_server.stop(0)

if __name__ == "__main__":
    asyncio.run(main())
