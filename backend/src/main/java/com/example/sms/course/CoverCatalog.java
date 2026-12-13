package com.example.sms.course;

import com.example.sms.common.ValidationEx;
import java.nio.charset.StandardCharsets;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Semaphore;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Service;

/** Store only versioned, whitelisted themes. A model failure must not block writes or reads. */
@Service
public class CoverCatalog {
    private static final Set<String> SUBJECTS = Set.of(
            "database","network","ai","tree","stats","python","java","web","chip","code",
            "matrix","geometry","calculus","space","physics","chemistry","biology","health",
            "geography","sea","nature","architecture","machine","music","photo","art",
            "language","history","literature","law","finance","mind","sport",
            "tea","clay","air","bean","dance","food","textile","stage","garden");
    private static final Set<String> PATTERNS = Set.of("atlas","brocade","lattice","cosmos");
    private static final Logger LOG = LoggerFactory.getLogger(CoverCatalog.class);
    private final Semaphore permit = new Semaphore(1);
    private boolean disabled;
    private TitleEncoder encoder;
    private final List<String> categories = new ArrayList<>();

    public CoverCatalog(@Value("${app.covers.semantic-enabled:true}") boolean enabled) {
        disabled = !enabled;
    }

    static String validate(String key) {
        if (key != null && key.length() <= 64 && key.startsWith("v1.")) {
            String[] parts = key.substring(3).split("\\.", -1);
            if (parts.length == 1 && (SUBJECTS.contains(parts[0]) || PATTERNS.contains(parts[0]))) return key;
            if (parts.length == 2 && SUBJECTS.contains(parts[0]) && SUBJECTS.contains(parts[1])
                    && !parts[0].equals(parts[1])) return key;
        }
        throw ValidationEx.field("coverKey", null, "请选择有效的课程封面");
    }

    public record Match(String motif, double score) {}
    public record Suggestions(boolean available, List<Match> matches) {}

    // Serialize CPU-bound inference; a busy request can immediately use the local drawings.
    public Suggestions suggest(String name) {
        var fallback = new Suggestions(false, List.of());
        if (!permit.tryAcquire()) return fallback;
        try {
            if (disabled) return fallback;
            if (encoder == null) {
                String topics = new ClassPathResource("covers/topics.txt").getContentAsString(StandardCharsets.UTF_8)
                        .replace("\r\n", "\n");
                for (String line : topics.lines().toList()) {
                    String[] fields = line.strip().split("\\s+");
                    if (!SUBJECTS.contains(fields[0])) throw new IllegalStateException("Unsupported cover theme");
                    for (int i = 1; i < fields.length; i++) categories.add(fields[0]);
                }
                encoder = new TitleEncoder(topics, categories.size());
            }
            float[] scores = encoder.similarities(Normalizer.normalize(name.strip(), Normalizer.Form.NFKC));
            Map<String, Float> best = new HashMap<>();
            for (int i = 0; i < scores.length; i++) {
                if (Float.isFinite(scores[i])) best.merge(categories.get(i), scores[i], Math::max);
            }
            return new Suggestions(true, best.entrySet().stream()
                    .map(e -> new Match(e.getKey(), Math.round(e.getValue() * 10000d) / 10000d))
                    .sorted(Comparator.comparingDouble(Match::score).reversed().thenComparing(Match::motif))
                    .limit(3).toList());
        } catch (Exception e) {
            disabled = true;
            LOG.warn("Course encoder unavailable. Falling back to local artwork.", e);
            return fallback;
        } finally {
            permit.release();
        }
    }
}
