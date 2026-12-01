"""
RF 5.8 - Sin disponibilidad (con M3, M4 y M8 simulados)
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy.orm import sessionmaker

from app.models.despacho import HistorialDespacho
from app.models.evento_notificacion import EventoNotificacion
from app.models.oferta import Oferta
from app.models.solicitud import Solicitud
from app.models.trazabilidad import EventoDespacho
from app.schemas.busqueda import ResultadoBusquedaM4
from app.services import clientes_m4, sin_disponibilidad
from app.services.clientes_m3 import ErrorIntegracionM3
from app.services.clientes_m4 import ConflictoReservaM4, ErrorIntegracionM4

CONDUCTOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
CONDUCTOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"


@pytest.fixture
def modulos(monkeypatch):
    """Simula los otros módulos y registra lo que M5 les pide."""
    estado = {
        "candidatos": [],
        "error_m4": False,
        "liberados": [],
        "reservados": [],
        "lotes": [],
        "metricas": [],
    }

    def buscar(*args, **kwargs):
        if estado["error_m4"]:
            raise ErrorIntegracionM4("M4 no respondió")
        return ResultadoBusquedaM4.model_validate({
            "conductores": [
                {
                    "conductor_id": conductor,
                    "distancia_origen_km": indice + 1,
                    "tipo_vehiculo": "AUTO",
                }
                for indice, conductor in enumerate(estado["candidatos"])
            ],
            "radio_aplicado_km": 5,
            "generado_en": "2026-11-22T21:00:00Z",
        })

    monkeypatch.setattr(clientes_m4, "buscar_candidatos", buscar)
    monkeypatch.setattr(
        clientes_m4, "reservar_conductor",
        lambda conductor_id, solicitud_id: estado["reservados"].append(conductor_id),
    )
    monkeypatch.setattr(
        clientes_m4, "liberar_conductor",
        lambda conductor_id, solicitud_id: estado["liberados"].append(conductor_id),
    )
    monkeypatch.setattr(
        "app.services.clientes_m3.enviar_lote_ofertas",
        lambda lote, token: estado["lotes"].append(lote),
    )
    monkeypatch.setattr(
        "app.services.despacho.obtener_token_servicio", lambda: "token"
    )
    monkeypatch.setattr(
        sin_disponibilidad, "registrar_solicitud_cerrada",
        lambda *args: estado["metricas"].append(args),
    )
    for variable in (
        "M8_URL", "BUSQUEDA_PLAZO_SEG", "BUSQUEDA_MAX_INTENTOS",
        "BUSQUEDA_ESPERA_REINTENTO_SEG",
    ):
        monkeypatch.delenv(variable, raising=False)
    return estado


def _fabrica(db):
    return sessionmaker(bind=db.get_bind())


def _hace(segundos):
    return datetime.now(timezone.utc) - timedelta(seconds=segundos)


def _solicitud(db, estado="buscando", antiguedad=5, reserva_id=None):
    solicitud = Solicitud(
        cliente_id=str(uuid4()),
        cliente_email="cliente@prueba.local",
        reserva_id=reserva_id,
        origen_latitud=-27.45,
        origen_longitud=-58.98,
        destino_latitud=-27.46,
        destino_longitud=-58.97,
        tipo_vehiculo="AUTO",
        estado=estado,
        fecha_creacion=_hace(antiguedad),
    )
    db.add(solicitud)
    db.commit()
    return solicitud.solicitud_id


def _oferta(db, solicitud_id, conductor=CONDUCTOR_A, estado="pendiente", vence_hace=-30):
    oferta = Oferta(
        solicitud_id=solicitud_id,
        conductor_id=conductor,
        estado=estado,
        creada_en=_hace(vence_hace + 30),
        vence_en=_hace(vence_hace),
    )
    db.add(oferta)
    db.commit()
    return oferta.oferta_id


def _estado(db, solicitud_id):
    db.expire_all()
    return db.get(Solicitud, solicitud_id).estado


def _motivos(db, solicitud_id):
    eventos = db.query(EventoDespacho).filter(
        EventoDespacho.solicitud_id == solicitud_id
    ).all()
    return [
        e.detalle["motivo"] for e in eventos
        if (e.detalle or {}).get("resultado") == "agotada"
    ]


def _avisos(db, solicitud_id):
    return db.query(EventoNotificacion).filter(
        EventoNotificacion.solicitud_id == solicitud_id,
        EventoNotificacion.tipo == "BUSQUEDA_SIN_CONDUCTOR",
    ).all()


# ── Período de búsqueda ─────────────────────────────────────────────────────

def test_plazo_vencido_cierra_cancela_ofertas_y_libera(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas, antiguedad=121)
    oferta_id = _oferta(db_pruebas, solicitud_id)

    resultado = sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id)

    assert resultado == "plazo_vencido"
    assert _estado(db_pruebas, solicitud_id) == "sin_disponibilidad"
    assert db_pruebas.get(Oferta, oferta_id).estado == "cancelada"
    assert modulos["liberados"] == [CONDUCTOR_A]
    assert modulos["metricas"] == [("sin_disponibilidad", "inmediata", "AUTO")]
    assert _motivos(db_pruebas, solicitud_id) == ["plazo_vencido"]


def test_plazo_se_puede_configurar(db_pruebas, modulos, monkeypatch):
    monkeypatch.setenv("BUSQUEDA_PLAZO_SEG", "20")
    solicitud_id = _solicitud(db_pruebas, antiguedad=25)

    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "plazo_vencido"


def test_configuracion_invalida_usa_valores_por_defecto(monkeypatch):
    monkeypatch.setenv("BUSQUEDA_PLAZO_SEG", "abc")
    monkeypatch.setenv("BUSQUEDA_MAX_INTENTOS", "0")

    assert sin_disponibilidad.plazo_busqueda_seg() == 120
    assert sin_disponibilidad.maximo_intentos() == 3


def test_el_plazo_cuenta_desde_que_empieza_la_busqueda(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas, antiguedad=500)
    db_pruebas.add(EventoDespacho(
        solicitud_id=solicitud_id,
        tipo_evento="busqueda",
        detalle={"resultado": "iniciada"},
        registrado_en=_hace(5),
    ))
    db_pruebas.commit()
    _oferta(db_pruebas, solicitud_id)

    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "esperando"
    assert _estado(db_pruebas, solicitud_id) == "buscando"


# ── Rondas y reintentos ─────────────────────────────────────────────────────

def test_con_ofertas_vigentes_se_sigue_esperando(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas)
    _oferta(db_pruebas, solicitud_id)

    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "esperando"
    assert modulos["reservados"] == []


def test_ofertas_rechazadas_generan_ronda_sin_repetir_conductores(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas)
    _oferta(db_pruebas, solicitud_id, CONDUCTOR_A, estado="rechazada")
    modulos["candidatos"] = [CONDUCTOR_A, CONDUCTOR_B]

    resultado = sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id)

    assert resultado == "reintento"
    assert modulos["reservados"] == [CONDUCTOR_B]
    assert len(modulos["lotes"]) == 1
    assert _estado(db_pruebas, solicitud_id) == "buscando"


def test_oferta_vencida_se_detecta_sin_que_nadie_consulte(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas, antiguedad=40)
    oferta_id = _oferta(db_pruebas, solicitud_id, vence_hace=5)
    modulos["candidatos"] = [CONDUCTOR_B]

    resultado = sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id)

    assert resultado == "reintento"
    assert db_pruebas.get(Oferta, oferta_id).estado == "vencida"


def test_sin_conductores_nuevos_cierra(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas)
    _oferta(db_pruebas, solicitud_id, CONDUCTOR_A, estado="rechazada")
    modulos["candidatos"] = [CONDUCTOR_A]

    resultado = sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id)

    assert resultado == "sin_candidatos"
    assert _estado(db_pruebas, solicitud_id) == "sin_disponibilidad"
    assert modulos["liberados"] == [CONDUCTOR_A]


def test_si_no_se_puede_reservar_a_nadie_cierra(db_pruebas, modulos, monkeypatch):
    def conflicto(**kwargs):
        raise ConflictoReservaM4("ya reservado")

    monkeypatch.setattr(clientes_m4, "reservar_conductor", conflicto)
    solicitud_id = _solicitud(db_pruebas)
    _oferta(db_pruebas, solicitud_id, CONDUCTOR_A, estado="rechazada")
    modulos["candidatos"] = [CONDUCTOR_B]

    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "sin_candidatos"


def test_al_agotar_los_intentos_cierra(db_pruebas, modulos, monkeypatch):
    monkeypatch.setenv("BUSQUEDA_MAX_INTENTOS", "2")
    solicitud_id = _solicitud(db_pruebas)
    _oferta(db_pruebas, solicitud_id, CONDUCTOR_A, estado="rechazada")
    modulos["candidatos"] = [CONDUCTOR_B]

    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "reintento"

    for oferta in db_pruebas.query(Oferta).filter(Oferta.estado == "pendiente"):
        oferta.estado = "rechazada"
    db_pruebas.commit()

    resultado = sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id)

    assert resultado == "intentos_agotados"
    assert _estado(db_pruebas, solicitud_id) == "sin_disponibilidad"
    assert sorted(modulos["liberados"]) == [CONDUCTOR_A, CONDUCTOR_B]


# ── Errores de integración ──────────────────────────────────────────────────

def test_busqueda_recien_iniciada_no_se_duplica(db_pruebas, modulos):
    """Mientras la búsqueda inicial está en curso todavía no hay ofertas."""
    solicitud_id = _solicitud(db_pruebas, antiguedad=5)
    modulos["candidatos"] = [CONDUCTOR_A]

    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "esperando"
    assert modulos["reservados"] == []


def test_busqueda_fallida_se_reintenta_tras_la_espera(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas, antiguedad=40)
    modulos["candidatos"] = [CONDUCTOR_A]

    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "reintento"
    assert modulos["reservados"] == [CONDUCTOR_A]


def test_error_de_m4_no_equivale_a_sin_conductores(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas, antiguedad=40)
    modulos["error_m4"] = True

    primero = sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id)
    # Antes de que pase la espera no vuelve a llamar a M4.
    segundo = sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id)

    assert primero == "error_integracion"
    assert segundo == "esperando"
    assert _estado(db_pruebas, solicitud_id) == "buscando"


def test_tras_recuperarse_de_un_error_la_ronda_siguiente_no_espera(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas, antiguedad=40)
    modulos["candidatos"] = [CONDUCTOR_A]
    # La búsqueda inicial no creó ofertas; el reintento sí.
    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "reintento"

    for oferta in db_pruebas.query(Oferta).filter(Oferta.solicitud_id == solicitud_id):
        oferta.estado = "rechazada"
    db_pruebas.commit()
    modulos["candidatos"] = [CONDUCTOR_A, CONDUCTOR_B]

    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "reintento"
    assert modulos["reservados"] == [CONDUCTOR_A, CONDUCTOR_B]


def test_error_de_m3_deja_las_ofertas_vigentes(db_pruebas, modulos, monkeypatch):
    def m3_caido(lote, token):
        raise ErrorIntegracionM3("M3 no disponible")

    monkeypatch.setattr("app.services.clientes_m3.enviar_lote_ofertas", m3_caido)
    solicitud_id = _solicitud(db_pruebas)
    _oferta(db_pruebas, solicitud_id, CONDUCTOR_A, estado="rechazada")
    modulos["candidatos"] = [CONDUCTOR_B]

    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "error_integracion"
    assert sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id) == "esperando"
    assert _estado(db_pruebas, solicitud_id) == "buscando"


def test_error_de_liberacion_no_revierte_el_cierre(db_pruebas, modulos, monkeypatch):
    def falla(**kwargs):
        raise ErrorIntegracionM4("M4 caído")

    monkeypatch.setattr(clientes_m4, "liberar_conductor", falla)
    solicitud_id = _solicitud(db_pruebas, antiguedad=121)
    _oferta(db_pruebas, solicitud_id)

    sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id)

    assert _estado(db_pruebas, solicitud_id) == "sin_disponibilidad"


# ── Concurrencia e idempotencia ─────────────────────────────────────────────

@pytest.mark.parametrize("estado", ["asignada", "cancelada", "pendiente"])
def test_no_pisa_otros_estados(db_pruebas, modulos, estado):
    solicitud_id = _solicitud(db_pruebas, estado=estado, antiguedad=500)

    cerrada = sin_disponibilidad.cerrar_sin_disponibilidad(
        db_pruebas, solicitud_id, "plazo_vencido"
    )

    assert cerrada is False
    assert _estado(db_pruebas, solicitud_id) == estado
    assert modulos["metricas"] == []


def test_cerrar_dos_veces_no_duplica(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas, antiguedad=121)

    sin_disponibilidad.revisar_solicitud(db_pruebas, solicitud_id)
    segunda = sin_disponibilidad.cerrar_sin_disponibilidad(
        db_pruebas, solicitud_id, "plazo_vencido"
    )

    assert segunda is False
    assert len(modulos["metricas"]) == 1
    cierres = db_pruebas.query(HistorialDespacho).filter(
        HistorialDespacho.id_solicitud == solicitud_id,
        HistorialDespacho.estado_nuevo == "sin_disponibilidad",
    ).count()
    assert cierres == 1


def test_vencimiento_no_pisa_una_oferta_aceptada(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas)
    oferta_id = _oferta(db_pruebas, solicitud_id, estado="aceptada", vence_hace=5)

    cantidad = sin_disponibilidad.vencer_ofertas(
        db_pruebas, solicitud_id, datetime.now(timezone.utc)
    )

    assert cantidad == 0
    assert db_pruebas.get(Oferta, oferta_id).estado == "aceptada"


# ── Aviso del resultado ─────────────────────────────────────────────────────

def test_revision_completa_cierra_y_avisa_una_sola_vez(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas, antiguedad=121)

    sin_disponibilidad.revisar_busquedas(_fabrica(db_pruebas))
    sin_disponibilidad.revisar_busquedas(_fabrica(db_pruebas))

    assert _estado(db_pruebas, solicitud_id) == "sin_disponibilidad"
    avisos = _avisos(db_pruebas, solicitud_id)
    assert len(avisos) == 1
    cuerpo = avisos[0].cuerpo
    assert cuerpo["tipo"] == "BUSQUEDA_SIN_CONDUCTOR"
    assert cuerpo["origen"] == "M5"
    assert cuerpo["solicitudId"] == solicitud_id
    assert cuerpo["destinatarios"][0]["rol"] == "CLIENTE"
    assert cuerpo["destinatarios"][0]["canalesPreferidos"] == ["PUSH", "EMAIL"]
    # Sin M8 configurado queda pendiente para el reintento.
    assert avisos[0].estado == "PENDIENTE"


def test_avisa_los_cierres_de_la_busqueda_inicial(db_pruebas, modulos):
    """El RF-5.3 cierra sin candidatos: el RF-5.8 informa ese resultado."""
    solicitud_id = _solicitud(
        db_pruebas, estado="sin_disponibilidad", reserva_id=str(uuid4())
    )
    db_pruebas.add(HistorialDespacho(
        id_solicitud=solicitud_id,
        estado_anterior="buscando",
        estado_nuevo="sin_disponibilidad",
        fecha_cambio=_hace(5),
    ))
    db_pruebas.commit()

    sin_disponibilidad.revisar_busquedas(_fabrica(db_pruebas))

    cuerpo = _avisos(db_pruebas, solicitud_id)[0].cuerpo
    assert cuerpo["reservaId"] == db_pruebas.get(Solicitud, solicitud_id).reserva_id
    assert cuerpo["destinatarios"][0]["canalesPreferidos"] == ["PUSH"]
    assert _motivos(db_pruebas, solicitud_id) == ["sin_candidatos"]


def test_no_avisa_cierres_antiguos(db_pruebas, modulos):
    solicitud_id = _solicitud(db_pruebas, estado="sin_disponibilidad")
    db_pruebas.add(HistorialDespacho(
        id_solicitud=solicitud_id,
        estado_anterior="buscando",
        estado_nuevo="sin_disponibilidad",
        fecha_cambio=_hace(7200),
    ))
    db_pruebas.commit()

    sin_disponibilidad.revisar_busquedas(_fabrica(db_pruebas))

    assert _avisos(db_pruebas, solicitud_id) == []
