import { campo, lista } from '../lib/api.js';

export const impl = 'G13';
export const raceLoser = null;
// Desde el 30/11 (PR #27) G13 expone GET /api/v1/solicitudes/{id}: el kit verifica la asignación guardada.
export const supportsParentReadback = true;
export const preflightRequired = true;
// La respuesta del conductor la manda M3 con su token de servicio (validar_token exige un JWT válido).
export const needsServiceToken = true;

const root = '/api/v1/solicitudes';
export function create(build, fixture, payload, key) {
  return build('POST', root, root, [201], fixture.token, payload, key);
}
// Desde el 30/11 la lista de ofertas exige un JWT: la pide el servicio (rol SERVICIO, sin chequeo de titularidad).
export function offers(build, id, service) {
  return build('GET', `${root}/${id}/ofertas`, `${root}/{id}/ofertas`, [200], service);
}
// RF-5.5 (PR #12, 1e888d6): M3 forwards the driver's answer with this body.
export function accept(build, offer, fixture, service) {
  const name = '/api/v1/ofertas/{id}/responder';
  return build('POST', name.replace('{id}', offer.oferta_id), name, [200], service, {
    solicitud_id: offer.solicitud_id, oferta_id: offer.oferta_id,
    conductor_id: offer.conductor_id, respuesta: 'aceptado',
  });
}
// A new acceptance answers {repetida: false}; a repeated one would mean the flow was not new.
// campo() in this repo's lib returns strings.
export function accepted(res) {
  return campo(res, 'repetida') === 'false';
}
// La consulta la hace el cliente titular, con su propio token (PR #27).
export function readback(build, id, fixture) {
  return build('GET', `${root}/${id}`, `${root}/{id}`, [200], fixture.token);
}
export function observed(res, id, fixture) {
  if (campo(res, 'solicitud_id') !== id || campo(res, 'cliente_id') !== fixture.clientId) return {};
  return { state: String(campo(res, 'estado')).toLowerCase(), driver: campo(res, 'conductor_id'), parent: true };
}
export const list = lista;
