"use strict";
// The page for people who connect an agent: shows a real request and its real answer.
{
    let chosen = STARTERS[0].query;
    let runId = 0;
    const run = $("run");
    const runState = $("run-state");
    const initialState = runState.textContent;
    const initialRunLabel = run.textContent;
    /** The arguments of the MCP tool are the same names as the REST parameters. */
    const params = (q) => {
        const p = toApiParams(q);
        p.set("limit", "1");
        return p;
    };
    const restUrl = (q) => `${location.origin}/api/v1/listings?${params(q)}`;
    const drawCall = () => {
        const args = [...params(chosen)].map(([k, v]) => `  ${k}: ${/^\d+$/.test(v) && k !== "model" ? v : JSON.stringify(v)}`);
        $("call").textContent = `search_vehicles({\n${args.join(",\n")}\n})`;
    };
    /** JSON with the keys in blue, so the shape stands out from the values. */
    const pretty = (value) => JSON.stringify(value, null, 2).split("\n").flatMap((line) => {
        const [, indent, key, rest] = /^(\s*)("[^"]+": )?(.*)$/.exec(line);
        return [indent, key ? h("span", { class: "k" }, key) : "", /^null,?$/.test(rest) ? h("span", { class: "nul" }, rest) : rest, "\n"]
            .filter((part) => part !== "")
            .map((part) => (typeof part === "string" ? document.createTextNode(part) : part));
    });
    $("picks").append(...STARTERS.map((s, i) => {
        const input = h("input", { type: "radio", name: "pick", ...(i ? {} : { checked: "" }) });
        input.addEventListener("change", () => {
            chosen = s.query;
            // Invalidate any pending answer before showing the newly chosen request.
            runId++;
            $("answer").replaceChildren();
            runState.textContent = initialState;
            run.disabled = false;
            run.textContent = initialRunLabel;
            drawCall();
        });
        return h("label", { class: "pick" }, input, miniPlate(s.query), h("small", {}, s.note));
    }));
    run.addEventListener("click", async () => {
        const currentRun = ++runId;
        const url = restUrl(chosen);
        $("answer").replaceChildren();
        const started = performance.now();
        run.disabled = true;
        $("run-state").textContent = "A ler os sites…";
        try {
            const answer = await api(url);
            if (currentRun !== runId)
                return;
            const seconds = ((performance.now() - started) / 1000).toFixed(1);
            $("run-state").textContent = `200 OK em ${seconds} s. ${count(answer.meta.total, "anúncio")} ${answer.meta.total === 1 ? "corresponde" : "correspondem"}, só o primeiro é mostrado.`;
            $("answer").replaceChildren(...pretty(answer));
        }
        catch (err) {
            if (currentRun !== runId)
                return;
            const e = err;
            $("run-state").textContent = e.status ? `${e.status}. ${e.message}` : e.message;
            $("answer").replaceChildren();
        }
        run.disabled = false;
        run.textContent = "Executar de novo";
    });
    $("cmd-claude").textContent = `claude mcp add --transport http motoradar ${location.origin}/mcp`;
    $("cmd-mcp").textContent = `${location.origin}/mcp`;
    $("cmd-rest").textContent = `GET ${location.origin}/api/v1/listings`;
    $("copy-curl").addEventListener("click", () => void copyText(`curl "${restUrl(chosen)}"`, $("copy-curl")));
    for (const b of document.querySelectorAll("[data-copy]")) {
        b.addEventListener("click", () => void copyText($(b.dataset.copy).textContent ?? "", b));
    }
    drawCall();
}
