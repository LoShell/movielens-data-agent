package com.jhz.movielens.web.agent;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.jhz.movielens.agent.protocol.ToolResult;
import com.jhz.movielens.agent.tool.Tool;
import com.jhz.movielens.web.config.MlProperties;
import com.jhz.movielens.web.config.PipelineProperties;
import java.nio.file.Path;
import java.nio.file.Files;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

/** Read-only algorithm tools never rebuild an unavailable graph implicitly. */
public final class GraphTool implements Tool {
    private final String algorithm;
    private final MlProperties ml;
    private final PipelineProperties pipeline;
    private final ObjectMapper mapper = new ObjectMapper();
    public GraphTool(String algorithm, MlProperties ml, PipelineProperties pipeline) {
        this.algorithm = algorithm; this.ml = ml; this.pipeline = pipeline;
    }
    @Override public String name() { return "graph_" + algorithm; }
    @Override public String description() {
        return "Iteration-3 " + algorithm + " on the validated training-only knowledge graph. "
            + "content/item_cf recommend movies (require userId); modularity/similarity_kmeans find movie communities; "
            + "pagerank/topic_pagerank rank network importance (not quality). Topic PageRank requires topic genre, movieId or userId. "
            + "build builds the graph; status checks graph readiness. Missing graph or inputs fail explicitly.";
    }
    @Override public JsonNode inputSchema() {
        ObjectNode schema = mapper.createObjectNode().put("type", "object");
        ObjectNode p = schema.putObject("properties");
        p.putObject("dataVersion").put("type", "string");
        for (String key : List.of("userId", "movieId", "count", "clusters"))
            p.putObject(key).put("type", "integer").put("minimum", 1);
        p.putObject("topic").put("type", "string").put("description", "Exact MovieLens genre, e.g. Comedy");
        p.putObject("exclude").put("type", "array").putObject("items").put("type", "integer");
        schema.putArray("required").add("dataVersion");
        schema.put("additionalProperties", false);
        return schema;
    }
    @Override public ToolResult execute(JsonNode input) {
        if (!ml.getCleanVersion().equals(input.path("dataVersion").asText()))
            return ToolResult.failure("GRAPH_VERSION_MISMATCH", "Use the registered clean version exactly.");
        Path root = Path.of(pipeline.getWorkingDirectory()).toAbsolutePath().normalize();
        Path python = Path.of(ml.getPython());
        if (!python.isAbsolute()) python = root.resolve(python);
        if (!Files.isRegularFile(python) && System.getProperty("os.name").startsWith("Windows"))
            python = root.resolve(".venv-ml/Scripts/python.exe");
        List<String> args = algorithm.equals("build") || algorithm.equals("status")
            ? List.of(python.toString(), "graph-analysis/graph.py", algorithm)
            : List.of(python.toString(), "graph-analysis/tasks.py", algorithm, "--input", input.toString());
        try {
            Process process = new ProcessBuilder(args).directory(root.toFile()).redirectErrorStream(true).start();
            CompletableFuture<String> output = CompletableFuture.supplyAsync(() -> {
                try { return new String(process.getInputStream().readAllBytes(), java.nio.charset.StandardCharsets.UTF_8); }
                catch (Exception e) { throw new RuntimeException(e); }
            });
            if (!process.waitFor(ml.getTimeout().toMillis(), TimeUnit.MILLISECONDS)) {
                process.destroyForcibly();
                return ToolResult.failure("GRAPH_TIMEOUT", "Graph tool timed out.");
            }
            String text = output.get(10, TimeUnit.SECONDS).trim();
            String last = text.lines().reduce((a,b) -> b).orElse("{}");
            JsonNode result = mapper.readTree(last);
            if (process.exitValue() != 0 || !"SUCCEEDED".equals(result.path("status").asText()))
                return ToolResult.failure("GRAPH_UNAVAILABLE", result.path("message").asText(text));
            if (!ml.getCleanVersion().equals(result.path("dataVersion").asText()))
                return ToolResult.failure("GRAPH_VERSION_MISMATCH", "Graph data version differs from registered input.");
            return ToolResult.success("Actual graph result available.", result);
        } catch (Exception e) { return ToolResult.failure("GRAPH_TOOL_FAILED", e.getMessage()); }
    }
}
