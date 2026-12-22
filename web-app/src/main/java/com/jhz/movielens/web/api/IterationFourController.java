package com.jhz.movielens.web.api;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@ConditionalOnProperty(name="movielens.demo.enabled", havingValue="true")
public class IterationFourController {
    private final Path root = Path.of("").toAbsolutePath();
    private final String pin = UUID.randomUUID().toString().substring(0, 12);
    private Process active;
    private String id;

    public IterationFourController() {
        System.out.println("Iteration 4 local demo PIN = " + pin);
    }

    private void authorize(String value) {
        if (!pin.equals(value)) throw new ResponseStatusException(HttpStatus.FORBIDDEN);
    }

    @PostMapping("/api/iteration4/run")
    public synchronized Map<String,String> run(@RequestHeader("X-Demo-Pin") String key,
            @RequestBody Map<String,String> params) throws java.io.IOException {
        authorize(key);
        if (active != null && active.isAlive()) throw new ResponseStatusException(HttpStatus.CONFLICT);
        String kind=params.getOrDefault("kind",""), mode=params.getOrDefault("mode","");
        String scope=params.getOrDefault("scope","");
        if (kind==null || mode==null || scope==null || !Set.of("pca","kmeans").contains(kind)
                || !Set.of("standard","ptc").contains(mode) || !Set.of("single","batch").contains(scope))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        String next = UUID.randomUUID().toString();
        Path dir = root.resolve("artifacts/iteration4/web").resolve(next);
        Files.createDirectories(dir);
        String python = System.getenv().getOrDefault("MOVIELENS_ML_PYTHON", ".venv-ml/bin/python");
        ProcessBuilder builder = new ProcessBuilder(python, "ml-analysis/iteration4_demo.py",
                kind, mode, scope, dir.toString());
        builder.environment().remove("JAVA_TOOL_OPTIONS");
        Process process = builder.directory(root.toFile()).redirectErrorStream(true)
                .redirectOutput(dir.resolve("demo.log").toFile()).start();
        active=process;
        id=next;
        Thread monitor = new Thread(() -> {
            try {
                if (process.waitFor(15, TimeUnit.MINUTES)) return;
            } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            process.descendants().forEach(p -> p.destroyForcibly());
            process.destroyForcibly();
        }, "iteration4-timeout");
        monitor.setDaemon(true);
        monitor.start();
        return Map.of("id", next);
    }

    @GetMapping(value="/api/iteration4/status/{task}", produces="application/json")
    public synchronized String status(@RequestHeader("X-Demo-Pin") String key,
            @PathVariable("task") String task) throws java.io.IOException {
        authorize(key);
        if (!task.equals(id)) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        Path state = root.resolve("artifacts/iteration4/web").resolve(id).resolve("state.json");
        boolean running=active.isAlive();
        if (Files.exists(state) && (running || active.exitValue()==0)) return Files.readString(state);
        return running ? "{\"status\":\"starting\"}" : "{\"status\":\"failed\",\"error\":\"请检查任务目录中的 demo.log\"}";
    }
}
