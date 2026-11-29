import { campo, lista } from '../lib/api.js';

export const impl = 'G13';
export const raceLoser = null;
export const supportsParentReadback = false;
export const preflightRequired = true;
export const needsServiceToken = false;

const root = '/api/v1/solicitudes';
export function create(build, fixture, payload, key) {
  return build('POST', root, root, [201], fixture.token, payload, key);
}
export function offers(build, id) {
  return build('GET', `${root}/${id}/ofertas`, `${root}/{id}/ofertas`, [200]);
}
export function accept(build, offer, fixture) {
  const name = '/api/v1/ofertas/{id}/respuesta';
  return build('PATCH', name.replace('{id}', offer.oferta_id), name, [200], null,
    { cliente_id: fixture.clientId, accion: 'ACEPTAR' });
}
export function accepted(res, offer, id) {
  return campo(res, 'id_oferta') === offer.oferta_id && campo(res, 'id_solicitud') === id &&
    campo(res, 'estado_oferta') === 'ACEPTADA' && campo(res, 'estado_solicitud') === 'ACEPTADA' &&
    Boolean(campo(res, 'mensaje'));
}
// This revision exposes only persisted offers, not the parent request. Neither
// the PATCH echo nor the accepted offer proves that the parent row was assigned.
export const readback = offers;
export function observed(res, id) {
  const winners = (lista(res) || []).filter((o) => o && o.solicitud_id === id && o.estado === 'aceptada');
  return { parent: false, driver: winners.length === 1 ? winners[0].conductor_id : null };
}
export const list = lista;
