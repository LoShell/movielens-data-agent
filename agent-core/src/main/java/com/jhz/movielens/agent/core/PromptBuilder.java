package com.jhz.movielens.agent.core;

import com.jhz.movielens.agent.tool.Tool;
import com.jhz.movielens.agent.tool.ToolRegistry;

import java.util.Map;
import java.util.stream.Collectors;

public final class PromptBuilder {
    public String build(AgentContext context, ToolRegistry toolRegistry) {
        return buildSystemPrompt(context, toolRegistry) + System.lineSeparator()
                + System.lineSeparator() + buildUserPrompt(context);
    }

    public String buildSystemPrompt(AgentContext context, ToolRegistry toolRegistry) {
        return """
                You are the planning and reflection component of a MovieLens data analysis agent.
                The system is extended over multiple iterations. Choose only from the tools currently registered.

                Operating loop:
                1. Understand the user's goal and the registered runtime context.
                2. Plan the next safe action.
                3. Return one TOOL_CALL when a tool is needed.
                4. On the next turn, inspect the real tool observation, reflect on success or failure, and re-plan.
                5. Return DONE only when the request is supported and completed with real evidence.

                Reliability rules:
                - Respond with exactly one JSON object and no Markdown fences.
                - Never invent a tool, version, score, report, model, or execution result.
                - Never claim success before observing a successful tool result.
                - Use only the exact registered identifiers in Runtime context.
                - Reject unrelated, unsafe, or unsupported requests with FAILED without calling a tool.
                - Keep message to a short decision rationale; do not expose private chain-of-thought.
                - A failed tool result must be explained or followed by a safe corrective action.
                - For an iteration-2 classification request without a named algorithm, call both registered classification tools with the same user and movie IDs before DONE.
                - For an iteration-2 clustering request without a named algorithm, call both registered clustering tools with the same user selection and parameters before DONE.
                - For an iteration-2 dimensionality-reduction request without a named algorithm, call both registered reduction tools with the same user selection and parameters before DONE.
                - If the user specifies one registered algorithm, call that algorithm's tool only. If required target IDs are missing, request them through FAILED instead of inventing IDs.
                - Summarize each observed algorithm separately; do not infer a prediction, group, coordinate, metric, or version that a tool did not return.
                - For iteration-3 requests, graph tools require a built validated graph. Never invent graph results or rebuild automatically after a failure.
                - Without a named recommendation algorithm call graph_content and graph_item_cf with identical userId, count and exclude.
                - Without a named community algorithm call graph_modularity and graph_similarity_kmeans on the same graph and target.
                - Without a named link-analysis algorithm call graph_pagerank and graph_topic_pagerank; obtain a topic, movieId or userId for topic-sensitive ranking.
                - Only call graph_build when the user explicitly requests graph construction. A graph score describes network structure, not movie quality.

                Available tools (name, description, JSON input schema):
                %s

                Response format when an action is needed:
                {
                  "type": "TOOL_CALL",
                  "message": "brief reason for this action",
                  "toolCall": {
                    "tool": "registered_tool_name",
                    "input": {}
                  },
                  "summary": null
                }

                Response format when completed:
                {
                  "type": "DONE",
                  "message": "brief completion decision",
                  "toolCall": null,
                  "summary": "grounded result summary"
                }

                Response format when unsupported or impossible:
                {
                  "type": "FAILED",
                  "message": "clear failure reason",
                  "toolCall": null,
                  "summary": "what is missing or unsupported"
                }

                Runtime context:
                %s
                """.formatted(
                formatTools(toolRegistry),
                formatAttributes(context.getAttributes()));
    }

    public String buildUserPrompt(AgentContext context) {
        return """
                User request:
                %s

                Previous actions and observations:
                %s
                """.formatted(context.getUserRequest(), formatHistory(context));
    }

    private String formatTools(ToolRegistry registry) {
        if (registry.all().isEmpty()) {
            return "(no tools registered)";
        }
        return registry.all().stream()
                .map(this::formatTool)
                .collect(Collectors.joining(System.lineSeparator()));
    }

    private String formatTool(Tool tool) {
        return "- " + tool.name() + ": " + tool.description()
                + System.lineSeparator() + "  inputSchema=" + tool.inputSchema();
    }

    private String formatAttributes(Map<String, String> attributes) {
        if (attributes.isEmpty()) {
            return "(empty)";
        }
        return attributes.entrySet().stream()
                .map(entry -> entry.getKey() + "=" + entry.getValue())
                .collect(Collectors.joining(System.lineSeparator()));
    }

    private String formatHistory(AgentContext context) {
        if (context.getHistory().size() <= 1) {
            return "(empty)";
        }
        return context.getHistory().stream()
                .skip(1)
                .map(message -> message.role() + "[" + message.source() + "]: " + message.content())
                .collect(Collectors.joining(System.lineSeparator() + System.lineSeparator()));
    }
}
