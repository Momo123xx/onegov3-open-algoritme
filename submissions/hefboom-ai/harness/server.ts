// A self-hosted harness for the civil servant: a durable agent on GreenPT (EU) whose tools are the pipeline's commands.
// The model talks to the civil servant only. It decides no outcome and writes no text a resident reads.
import { type ChildProcess, execFile, spawn } from "node:child_process";
import { mkdir, readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { networkInterfaces } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import { createModels, createProvider, envApiKeyAuth, type Model } from "@earendil-works/pi-ai";
import { openAICompletionsApi } from "@earendil-works/pi-ai/api/openai-completions.lazy";
import { createRegistry, defineExtension, defineTool, Harness, section } from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { obj, str } from "@earendil-works/pi-schema";

const here = dirname(fileURLToPath(import.meta.url));
const data = join(here, ".data");
const out = join(data, "out");
const context = BACKGROUND_CONTEXT;
const run = promisify(execFile);

const lan = Object.values(networkInterfaces()).flat().find((a) => a && a.family === "IPv4" && !a.internal)?.address;
const PORT = Number(process.env.HARNESS_PORT ?? 8770);
const LETTERS = process.env.LETTER_BASE_URL ?? `http://${lan}:8771`;
const MODEL_ID = process.env.HARNESS_MODEL ?? "deepseek-v4.1-flash-1017";
if (!process.env.GREENPT_API_KEY?.trim()) throw new Error("GREENPT_API_KEY is missing from the environment");

const pipeline = async (...args: string[]) =>
	JSON.parse((await run("python3", ["-B", join(here, "pipeline.py"), ...args], { cwd: here })).stdout);

// --- model: one provider, one pinned snapshot, EU endpoint ---
const model: Model<"openai-completions"> = {
	id: MODEL_ID, name: "DeepSeek V4.1 Flash (GreenPT, EU)", api: "openai-completions", provider: "greenpt",
	baseUrl: "https://api.greenpt.ai/v1", reasoning: false, input: ["text"],
	cost: { input: 0.36, output: 1.45, cacheRead: 0.04, cacheWrite: 0 }, contextWindow: 1_000_000, maxTokens: 4000,
	compat: { supportsDeveloperRole: false, supportsReasoningEffort: false },
};
const models = createModels();
models.setProvider(createProvider({
	id: "greenpt", name: "GreenPT", baseUrl: model.baseUrl,
	auth: { apiKey: envApiKeyAuth("GreenPT API key", ["GREENPT_API_KEY"]) }, models: [model], api: openAICompletionsApi(),
}));

// --- the list: every known case, with what the pipeline produced for it so far ---
type CaseRow = { case: string; made: boolean; rule?: string; decision?: string; heading?: string; letterUrl?: string; pageUrl?: string };
let cases: CaseRow[] = [];
const refreshCases = async () => {
	cases = ((await pipeline("status", out)) as CaseRow[]).map((row) =>
		row.heading ? { ...row, letterUrl: `${LETTERS}/letter/${row.case}`, pageUrl: `${LETTERS}/case/${row.case}` } : row);
};

// --- tools: each one runs a fixed command and reports what it returned ---
const text = (value: unknown) => [{ type: "text" as const, text: JSON.stringify(value) }];
const listCases = defineTool({
	name: "list_cases",
	description: "List the fictional test cases the pipeline can process.",
	parameters: obj({}),
	replay: "safe",
	execute: async () => ({ output: text(await pipeline("cases")) }),
});
const makeLetter = defineTool({
	name: "make_letter",
	description: "Produce the letter for one fictional case, end to end: the rule that applied, the municipality's decision, and every sentence of the letter with its sources. The letter then shows beside the conversation.",
	parameters: obj({ case: str() }),
	replay: "safe",
	execute: async (args) => {
		const result = await pipeline("make", args.case, out);
		await refreshCases();
		const shown = result.letter ? { case: args.case, letterUrl: `${LETTERS}/letter/${args.case}`, pageUrl: `${LETTERS}/case/${args.case}` } : undefined;
		return { output: text(result), details: { rule: result.rule?.id, decision: result.decision?.result ?? result.decision?.stage, refused: result.refused, shown } };
	},
});
const inspectLetter = defineTool({
	name: "inspect_letter",
	description: "Read back a letter that was already produced: every sentence with the sources it cites.",
	parameters: obj({ case: str() }),
	replay: "safe",
	execute: async (args) => ({ output: text(await pipeline("inspect", args.case, out)) }),
});

const registry = createRegistry();
registry.install(defineExtension({
	name: "letters",
	tools: [listCases, makeLetter, inspectLetter],
	sections: [section("role", () => [
		"You assist a civil servant who prepares letters that explain an algorithm's outcome to a resident.",
		"Rules you never break:",
		"- You decide no outcome and state no fact about a case yourself. Call a tool and report what it returned.",
		"- You write no text for the resident. The letter's sentences come from approved pieces; quote them, never reword them.",
		"- When the pipeline refuses a case, say so and say what is missing. Do not fill the gap.",
		"- All cases are fictional test cases.",
		"Answer briefly, in the language the civil servant writes in. Name the rule and the sources when asked why.",
	].join("\n"), { tag: false })],
}));

// --- durable state: one SQLite file; a restart continues the same conversation ---
await mkdir(out, { recursive: true });
await refreshCases();
const harness = await Harness.open(await openNodeSqliteStorage(join(data, "harness.sqlite")), { models, registry }, context);
const root = await harness.root(context, { agent: { model: { provider: "greenpt", modelId: MODEL_ID } } });
const watch = await root.watch(context, { min: 200, max: 400 });
let view = watch.value;
watch.start(async (call) => { if (call.kind === "value") view = call.value; });

// --- the letter server: the product's own, serving only what the harness produced ---
let letters: ChildProcess | undefined;
const startLetters = () => {
	letters = spawn("python3", ["-B", join(here, "pipeline.py"), "serve", LETTERS, out], { cwd: here, stdio: ["ignore", "inherit", "inherit"] });
};
startLetters();

const state = () => ({ model: MODEL_ID, cases, entries: view.entries, live: view.docs["pi.live"], inbox: view.docs["pi.inbox"], usage: view.docs["pi.usage"] });
const body = async (request: AsyncIterable<Buffer>) => { let raw = ""; for await (const chunk of request) raw += chunk; return JSON.parse(raw || "{}"); };

const server = createServer(async (request, response) => {
	const send = (status: number, type: string, payload: string | Buffer) => { response.writeHead(status, { "Content-Type": type, "Cache-Control": "no-store" }); response.end(payload); };
	try {
		if (request.method === "GET" && request.url === "/") return send(200, "text/html; charset=utf-8", await readFile(join(here, "index.html")));
		if (request.method === "GET" && request.url === "/api/state") return send(200, "application/json", JSON.stringify(state()));
		if (request.method === "POST" && request.url === "/api/message") {
			const { content } = await body(request);
			if (typeof content !== "string" || !content.trim() || content.length > 2000) return send(400, "application/json", '{"error":"content"}');
			await root.submit({ type: "input", content: content.trim() }, context);
			return send(202, "application/json", "{}");
		}
		send(404, "text/plain", "not found");
	} catch (error) {
		send(500, "application/json", JSON.stringify({ error: String(error) }));
	}
});
server.listen(PORT, "127.0.0.1", () => console.log(`harness  http://127.0.0.1:${PORT}\nletters  ${LETTERS}\nmodel    ${MODEL_ID} via GreenPT (EU)`));

const stop = async () => { letters?.kill(); server.close(); await harness.close(context); process.exit(0); };
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
