// Scouting desk motion layer. Arms scouting-motion.css after the first paint so
// initial content is never delayed or faded, and keeps it off for visitors who
// prefer reduced motion. It adds no listeners that change routing, focus,
// visibility or data; it only toggles one class on <html>.
(() => {
  const root = document.documentElement;
  const query = typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : null;
  if (!query) return;

  let armed = false;
  function sync() {
    root.classList.toggle("motion-ready", armed && !query.matches);
  }
  function arm() {
    requestAnimationFrame(() => requestAnimationFrame(() => {
      armed = true;
      sync();
    }));
  }

  if (typeof query.addEventListener === "function") query.addEventListener("change", sync);
  if (document.readyState === "complete") arm();
  else window.addEventListener("load", arm, {once: true});
})();
