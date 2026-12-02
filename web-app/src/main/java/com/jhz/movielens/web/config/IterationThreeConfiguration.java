package com.jhz.movielens.web.config;

import com.jhz.movielens.agent.tool.Tool;
import com.jhz.movielens.web.agent.GraphTool;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class IterationThreeConfiguration {
    @Bean Tool graphBuild(MlProperties m, PipelineProperties p) { return new GraphTool("build", m, p); }
    @Bean Tool graphStatus(MlProperties m, PipelineProperties p) { return new GraphTool("status", m, p); }
    @Bean Tool graphContent(MlProperties m, PipelineProperties p) { return new GraphTool("content", m, p); }
    @Bean Tool graphItemCf(MlProperties m, PipelineProperties p) { return new GraphTool("item_cf", m, p); }
    @Bean Tool graphModularity(MlProperties m, PipelineProperties p) { return new GraphTool("modularity", m, p); }
    @Bean Tool graphKmeans(MlProperties m, PipelineProperties p) { return new GraphTool("similarity_kmeans", m, p); }
    @Bean Tool graphPageRank(MlProperties m, PipelineProperties p) { return new GraphTool("pagerank", m, p); }
    @Bean Tool graphTopicPageRank(MlProperties m, PipelineProperties p) { return new GraphTool("topic_pagerank", m, p); }
}
