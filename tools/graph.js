// Draws graphview.py's boxes and links as one SVG string; ELK (elk.bundled.js) places them.
async function graphSvg(view) {
  if (!view.boxes.length) return '';
  const esc = s => String(s).replace(/[&<>"]/g, c => '&#' + c.charCodeAt(0) + ';');
  const wide = b => Math.max(70, 16 + 7 * Math.max(b.name.length, b.sub.length));
  const tall = b => Math.max(40, 9 * Math.max(view.links.filter(l => l.to === b.id).length, view.links.filter(l => l.from === b.id).length));   // room for every arrowhead
  const kinds = new Map(view.links.map((l, i) => ['l' + i, l])), boxes = new Map(view.boxes.map(b => [b.id, b]));
  const out = await new ELK().layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered', 'elk.direction': view.across ? 'RIGHT' : 'DOWN', 'elk.edgeRouting': 'ORTHOGONAL',
      'elk.layered.spacing.nodeNodeBetweenLayers': '46', 'elk.spacing.nodeNode': view.across ? '12' : '24',
    },
    children: view.boxes.map(b => ({id: b.id, width: wide(b), height: tall(b)})),
    edges: view.links.map((l, i) => ({id: 'l' + i, sources: [l.from], targets: [l.to]})),
  });
  const line = pts => {                       // straight runs with rounded corners
    const toward = (p, q) => {const n = Math.hypot(q.x - p.x, q.y - p.y) || 1, k = Math.min(8, n / 2) / n; return (p.x + (q.x - p.x) * k).toFixed(1) + ' ' + (p.y + (q.y - p.y) * k).toFixed(1);};
    return pts.map((p, i) => !i ? `M${p.x.toFixed(1)} ${p.y.toFixed(1)}` : i === pts.length - 1 ? `L${p.x.toFixed(1)} ${p.y.toFixed(1)}`
      : `L${toward(p, pts[i - 1])}Q${p.x.toFixed(1)} ${p.y.toFixed(1)} ${toward(p, pts[i + 1])}`).join('');
  };
  const arrows = out.edges.map(e => {
    const l = kinds.get(e.id), s = e.sections[0];
    return `<path class="${l.kind}" d="${line([s.startPoint, ...(s.bendPoints || []), s.endPoint])}" marker-end="url(#tip)">`
      + `<title>${esc(l.from)} imports ${esc(l.to)}${l.n > 1 ? ' (' + l.n + ' imports)' : ''}</title></path>`;
  });
  const drawn = out.children.map(c => {
    const b = boxes.get(c.id), mid = c.x + c.width / 2, top = c.y + c.height / 2 - 20;
    return `<a class="${b.kind}" data-at="${esc(b.id)}"><title>${esc(b.id)}</title>`
      + `<rect x="${c.x}" y="${c.y}" width="${c.width}" height="${c.height}" rx="6"/><text x="${mid}" y="${top + 17}" text-anchor="middle">${esc(b.name)}</text>`
      + `<text class="sub" x="${mid}" y="${top + 32}" text-anchor="middle">${esc(b.sub)}</text></a>`;
  });
  return `<svg class="graph" xmlns="http://www.w3.org/2000/svg" width="${Math.ceil(out.width)}" height="${Math.ceil(out.height)}" role="group" aria-label="Import graph, ${drawn.length} boxes">`
    + '<defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0L8 4L0 8z"/></marker></defs>'
    + arrows.join('') + drawn.join('') + '</svg>';
}
if (typeof module !== 'undefined') module.exports = {graphSvg};
