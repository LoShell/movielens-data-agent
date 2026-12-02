package com.jhz.movielens.web.api;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jhz.movielens.agent.protocol.ToolResult;
import com.jhz.movielens.web.agent.GraphTool;
import com.jhz.movielens.web.config.MlProperties;
import com.jhz.movielens.web.config.PipelineProperties;
import com.jhz.movielens.web.config.JsonTreeConverter;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class GraphController {
    private final MlProperties ml;
    private final PipelineProperties pipeline;
    public GraphController(MlProperties ml, PipelineProperties pipeline) { this.ml=ml; this.pipeline=pipeline; }
    @GetMapping("/api/graph/status")
    public Map<String,Object> status() {
        ToolResult result = new GraphTool("status",ml,pipeline).execute(new ObjectMapper().createObjectNode().put("dataVersion",ml.getCleanVersion()));
        return Map.of("success", result.success(), "message", result.message(), "data", new JsonTreeConverter().toWebMap(result.data()));
    }
}
