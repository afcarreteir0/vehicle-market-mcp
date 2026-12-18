"use strict";
// The car (or motorcycle) that drives while a search runs. It creeps along while the sites are being read,
// jumps ahead each time one answers, and reaches the flag when the last one has.
const road = (() => {
    const ride = $("ride");
    const box = $("road");
    const calm = matchMedia("(prefers-reduced-motion: reduce)");
    let timer;
    let at = 0; // 0 = start of the road, 1 = the flag
    let limit = 0; // how far it may creep before another site answers
    const place = (p) => {
        at = p;
        ride.style.setProperty("--p", p.toFixed(3));
    };
    return {
        /** Back to the start line, engine running. */
        start(sites) {
            window.clearInterval(timer);
            box.classList.remove("arrived", "finishing");
            ride.style.transition = "none";
            place(0);
            void ride.offsetWidth; // so it doesn't drive backwards
            ride.style.transition = "";
            limit = 0.85 / sites;
            timer = window.setInterval(() => place(Math.max(at, at + (limit - at) * 0.07)), 350); // forwards only
        },
        /** `done` of `total` sites have answered. */
        report(done, total) {
            place(Math.max(at, Math.min(0.92, done / total))); // the flag is for arrive()
            limit = Math.min(0.92, (done + 0.85) / total);
        },
        /** Drive the last stretch. Resolves once it has stopped at the flag. */
        arrive() {
            window.clearInterval(timer);
            place(1);
            if (calm.matches)
                return Promise.resolve();
            box.classList.add("finishing");
            return new Promise((done) => window.setTimeout(() => {
                box.classList.add("arrived");
                window.setTimeout(done, 380); // a moment at the flag
            }, 850));
        },
        /** The search was left or replaced. */
        stop() {
            window.clearInterval(timer);
        },
    };
})();
