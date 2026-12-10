// Read-only registration capability. No address, snapshot selector, or send operation.
import { defineExtension, defineTool, section } from "@earendil-works/pi-durable";
import { obj } from "@earendil-works/pi-schema";

type Command = "check_registration" | "draft_owner_signal";

export function registerExtension(pipeline: (command: Command) => Promise<unknown>) {
	const registrationTool = (name: Command, description: string) => defineTool({
		name, description, parameters: obj({}), replay: "safe",
		execute: async () => ({ output: [{ type: "text" as const, text: JSON.stringify(await pipeline(name)) }] }),
	});
	return defineExtension({
		name: "register",
		tools: [
			registrationTool("check_registration", "Check the fixed local Gezag registration snapshot for the R08 objection-route field. This does not fetch or check the live register."),
			registrationTool("draft_owner_signal", "Show the reviewed, unsent owner draft about the missing R08 field in that fixed snapshot. This does not send or publish anything."),
		],
		sections: [section("register_scope", () => [
			"A registration check describes only the pinned local snapshot, not the live register or the existence of routes outside the register.",
			"An owner signal is an unsent draft for the registration owner, never a resident letter or an action to send or publish.",
		].join("\n"), { tag: false })],
	});
}
