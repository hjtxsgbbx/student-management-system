package com.example.sms.results;

import com.example.sms.auth.AuthContext;
import java.util.Map;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/results/transcript")
public class TranscriptController {
    private final TranscriptService transcripts;
    private final ResultStore store;

    public TranscriptController(TranscriptService transcripts, ResultStore store) {
        this.transcripts = transcripts;
        this.store = store;
    }

    @GetMapping
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public TranscriptService.Portfolio current() {
        return transcripts.portfolio(AuthContext.requireStudent().userId());
    }

    @PostMapping("/{termId}")
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String, Integer> archive(@PathVariable String termId) {
        String studentId = AuthContext.requireStudent().userId();
        store.lock();
        int revision = transcripts.archive(studentId, termId);
        if (revision == 0) throw ResultStore.missing();
        return Map.of("revision", revision);
    }

    @GetMapping("/{termId}/{revision}")
    public TranscriptService.Term version(@PathVariable String termId, @PathVariable int revision) {
        return transcripts.read(AuthContext.requireStudent().userId(), termId, revision);
    }
}
