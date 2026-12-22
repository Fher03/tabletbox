// Extensión de Spicetify: envía lo que suena y la cola al puente local de PhoneBox y ejecuta los toques de la tablet.
(function phoneboxCola() {
  const S = window.Spicetify, P = S?.Player, api = S?.Platform?.PlayerAPI;
  if (!P?.origin || !api) { setTimeout(phoneboxCola, 500); return; }
  let ws = null, wait = 1000, last = '', timer = 0, seekMark = null;
  const cover = (u) => typeof u !== 'string' ? '' : u.replace('spotify:image:', 'https://i.scdn.co/image/');
  const safe = (f, d) => { try { const v = f(); return v ?? d; } catch (_) { return d; } };
  // Spotify entrega las canciones en dos formas: la de la API (name, artists) y la interna (contextTrack.metadata)
  const plain = (t) => {
    const m = t?.contextTrack?.metadata || t?.metadata || {};
    const imgs = t?.album?.images || t?.images || [];
    const artists = (t?.artists || []).map((a) => a.name).filter(Boolean).join(', ')
      || [m.artist_name, m['artist_name:1'], m['artist_name:2']].filter(Boolean).join(', ');
    return { title: t?.name || m.title || '', artist: artists || t?.show?.name || m.album_title || '',
      album: t?.album?.name || m.album_title || '', durMs: Number(t?.duration?.milliseconds ?? m.duration) || 0,
      small: cover(imgs[0]?.url || m.image_small_url || m.image_url),
      large: cover(m.image_xlarge_url || m.image_large_url || imgs[imgs.length - 1]?.url || imgs[0]?.url || m.image_url) };
  };
  function nextTracks() {
    const q = safe(() => api.getQueue(), null);
    let list = q && !q.then ? [...(q.queued || []), ...(q.nextUp || [])] : [];
    if (!list.length) list = safe(() => S.Queue.nextTracks, []) || [];
    return list.filter((t) => {
      const uri = t?.uri || t?.contextTrack?.uri || '', m = t?.contextTrack?.metadata || t?.metadata || {};
      return uri && !uri.startsWith('spotify:delimiter') && m.hidden !== 'true' && plain(t).title;
    }).slice(0, 30);
  }
  function snapshot() {
    const item = P.data?.item, cur = plain(item);
    return { open: true, live: true, playing: !!item && P.isPlaying(), title: cur.title, artist: cur.artist, album: cur.album,
      cover: cur.large, durMs: P.getDuration() || cur.durMs, volume: Math.round(safe(() => P.getVolume(), 0) * 100),
      shuffle: !!safe(() => P.getShuffle(), false), repeat: safe(() => P.getRepeat(), 0), liked: !!safe(() => P.getHeart(), false),
      queue: nextTracks().map((t) => { const p = plain(t); return { title: p.title, artist: p.artist, cover: p.small, durMs: p.durMs }; }) };
  }
  function send() {
    if (ws?.readyState !== 1) return;
    const now = Date.now(), pos = P.getProgress() || 0, s = snapshot(), key = JSON.stringify(s);
    // la posición avanza sola en la tablet: solo se reenvía si alguien saltó dentro de la canción
    const expected = seekMark ? seekMark.pos + (seekMark.playing ? now - seekMark.at : 0) : -1e9;
    if (key === last && Math.abs(pos - expected) < 1500) return;
    last = key; seekMark = { pos, at: now, playing: s.playing };
    ws.send(JSON.stringify({ ...s, posMs: Math.round(pos), at: now }));
  }
  const soon = (ms = 80) => { clearTimeout(timer); timer = setTimeout(send, ms); };
  const run = {
    play: () => P.togglePlay(), next: () => P.next(), prev: () => P.back(),
    seek: (v) => P.seek(v * 1000), volume: (v) => P.setVolume(v / 100),
    queue: (v) => { const t = nextTracks()[v]; if (t) return api.skipTo(t.contextTrack ? { uri: t.contextTrack.uri, uid: t.contextTrack.uid } : t); },
    shuffle: () => P.toggleShuffle(), repeat: () => P.toggleRepeat(), like: () => P.toggleHeart(),
  };
  function connect() {
    ws = new WebSocket('ws://127.0.0.1:8799/');
    ws.onopen = () => { wait = 1000; last = ''; send(); };
    ws.onmessage = async (e) => {
      try { const m = JSON.parse(e.data); await run[m.cmd]?.(Number(m.value) || 0); } catch (err) { console.error('[phonebox]', err); }
      soon(); setTimeout(send, 500);
    };
    ws.onclose = () => { setTimeout(connect, wait); wait = Math.min(wait * 2, 15000); };
  }
  for (const ev of ['songchange', 'onplaypause']) P.addEventListener(ev, () => soon());
  safe(() => api.getEvents().addListener('queue_update', () => soon()));
  setInterval(send, 1000);
  connect();
})();
