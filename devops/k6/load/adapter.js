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
// RF-5.5 (PR #12, 1e888d6): M3 forwards the driver's answer with this body.
export function accept(build, offer) {
  const name = '/api/v1/ofertas/{id}/responder';
  return build('POST', name.replace('{id}', offer.oferta_id), name, [200], null, {
    solicitud_id: offer.solicitud_id, oferta_id: offer.oferta_id,
    conductor_id: offer.conductor_id, respuesta: 'aceptado',
  });
}
// A new acceptance answers {repetida: false}; a repeated one would mean the flow was not new.
// campo() in this repo's lib returns strings.
export function accepted(res) {
  return campo(res, 'repetida') === 'false';
}
// This revision exposes only persisted offers, not the parent request. Neither
// the acceptance answer nor the accepted offer proves that the parent row was assigned.
export const readback = offers;
export function observed(res, id) {
  const winners = (lista(res) || []).filter((o) => o && o.solicitud_id === id && o.estado === 'aceptada');
  return { parent: false, driver: winners.length === 1 ? winners[0].conductor_id : null };
}
export const list = lista;
