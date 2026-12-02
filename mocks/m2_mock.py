from fastapi import FastAPI

app = FastAPI(title="Mock M2 - Clientes")

@app.get("/api/v1/clientes/{cliente_id}/estado-cuenta")
@app.get("/clientes/{cliente_id}/habilitacion")
def estado_cliente(cliente_id: str):
    return {
        "clienteId": cliente_id,
        "cliente_id": cliente_id,
        "estado": "ACTIVO",
        "habilitado": True,
        "bloqueosVigentes": []
    }