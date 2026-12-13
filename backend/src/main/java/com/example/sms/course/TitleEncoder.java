package com.example.sms.course;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import org.springframework.core.io.ClassPathResource;

/**
 * Fixed BGE-small-zh-v1.5 encoder for short titles only. See tools/export_cover_encoder.py
 * for the binary layout. No native runtime or network needed. All shared weights are read-only.
 */
final class TitleEncoder {
    private static final int WIDTH = 512, HEAD = 64, LIMIT = 34, VOCAB = 21128;
    private static final Pattern WORD = Pattern.compile("\\p{IsHan}|[\\p{L}\\p{N}&&[^\\p{IsHan}]]+|[^\\p{Z}\\p{C}\\s]");
    private final Map<String, Integer> vocabulary = new HashMap<>();
    private final float[][] references;
    private final float[][] position;
    private final byte[][] words = new byte[VOCAB][WIDTH];
    private final float[] scales;
    private final LayerNorm inputNorm;
    private final Block[] layers = new Block[4];

    TitleEncoder(String topics, int count) throws IOException, NoSuchAlgorithmException {
        var tokens = new ClassPathResource("covers/vocab.txt").getContentAsString(StandardCharsets.UTF_8).lines().toList();
        if (tokens.size() != VOCAB) throw new IOException("Invalid BGE vocabulary");
        for (int i = 0; i < tokens.size(); i++) vocabulary.put(tokens.get(i), i);
        var digest = MessageDigest.getInstance("SHA-256");
        try (var raw = new ClassPathResource("covers/bge-q8.bin").getInputStream();
             var in = new DataInputStream(new BufferedInputStream(raw))) {
            byte[] expected = digest.digest(topics.strip().getBytes(StandardCharsets.UTF_8));
            if (in.readInt() != 0x42474531 || in.readInt() != count || !Arrays.equals(in.readNBytes(32), expected))
                throw new IOException("Re-export course encoder after editing topics");
            references = new float[count][];
            for (int i = 0; i < count; i++) references[i] = vector(in, WIDTH);
            scales = vector(in, VOCAB);
            for (var row : words) in.readFully(row);
            position = new float[LIMIT][];
            for (int i = 0; i < LIMIT; i++) position[i] = vector(in, WIDTH);
            inputNorm = new LayerNorm(in);
            for (int i = 0; i < layers.length; i++) layers[i] = new Block(in);
            if (in.read() != -1) throw new IOException("Unexpected bytes after BGE weights");
        }
    }

    private static float[] vector(DataInputStream in, int n) throws IOException {
        float[] a = new float[n];
        for (int i = 0; i < n; i++) a[i] = in.readFloat();
        return a;
    }

    // Basic tokenization and longest-match WordPiece for this case-sensitive Chinese vocabulary.
    private List<Integer> tokenize(String text) {
        List<Integer> ids = new ArrayList<>();
        ids.add(vocabulary.get("[CLS]"));
        var wordsFound = WORD.matcher(text);
        while (wordsFound.find() && ids.size() < LIMIT - 1) {
            String word = wordsFound.group();
            int first = ids.size();
            for (int start = 0; start < word.length() && ids.size() < LIMIT - 1;) {
                int end = word.length();
                Integer id = null;
                while (end > start) {
                    id = vocabulary.get((start == 0 ? "" : "##") + word.substring(start, end));
                    if (id != null) break;
                    end--;
                }
                if (id == null) {
                    ids.subList(first, ids.size()).clear();
                    ids.add(vocabulary.get("[UNK]"));
                    break;
                }
                ids.add(id);
                start = end;
            }
        }
        ids.add(vocabulary.get("[SEP]"));
        return ids;
    }

    float[] similarities(String text) {
        var ids = tokenize(text);
        float[][] states = new float[ids.size()][WIDTH];
        for (int i = 0; i < states.length; i++) {
            int id = ids.get(i);
            for (int d = 0; d < WIDTH; d++) states[i][d] = position[i][d] + words[id][d] * scales[id];
            inputNorm.apply(states[i], null);
        }
        for (var layer : layers) layer.apply(states);
        float[] cls = states[0];
        double norm = Math.sqrt(dot(cls, cls));
        float[] scores = new float[references.length];
        for (int i = 0; i < scores.length; i++) scores[i] = (float)(dot(cls, references[i]) / norm);
        return scores;
    }

    private static float dot(float[] a, float[] b) {
        float sum = 0;
        for (int i = 0; i < a.length; i++) sum += a[i] * b[i];
        return sum;
    }

    private record LayerNorm(float[] weight, float[] bias) {
        LayerNorm(DataInputStream in) throws IOException { this(vector(in, WIDTH), vector(in, WIDTH)); }

        void apply(float[] x, float[] residual) {
            double mean = 0, variance = 0;
            for (int i = 0; i < WIDTH; i++) {
                if (residual != null) x[i] += residual[i];
                mean += x[i];
            }
            mean /= WIDTH;
            for (float v : x) variance += (v - mean) * (v - mean);
            double sigma = Math.sqrt(variance / WIDTH + 1e-12);
            for (int i = 0; i < WIDTH; i++) x[i] = (float)((x[i] - mean) / sigma) * weight[i] + bias[i];
        }
    }

    private static final class Dense {
        final float[][] weight;
        final float[] bias;

        Dense(DataInputStream in, int inputs, int outputs) throws IOException {
            float[] scales = vector(in, outputs);
            weight = new float[outputs][inputs];
            byte[] row = new byte[inputs];
            for (int i = 0; i < outputs; i++) {
                in.readFully(row);
                for (int j = 0; j < inputs; j++) weight[i][j] = row[j] * scales[i];
            }
            bias = vector(in, outputs);
        }

        float[] apply(float[] x) {
            float[] out = new float[weight.length];
            for (int i = 0; i < weight.length; i++) out[i] = bias[i] + dot(x, weight[i]);
            return out;
        }
    }

    private static final class Block {
        final Dense query, key, value, projection, expand, reduce;
        final LayerNorm attentionNorm, outputNorm;

        Block(DataInputStream in) throws IOException {
            query = new Dense(in, WIDTH, WIDTH);
            key = new Dense(in, WIDTH, WIDTH);
            value = new Dense(in, WIDTH, WIDTH);
            projection = new Dense(in, WIDTH, WIDTH);
            attentionNorm = new LayerNorm(in);
            expand = new Dense(in, WIDTH, WIDTH * 4);
            reduce = new Dense(in, WIDTH * 4, WIDTH);
            outputNorm = new LayerNorm(in);
        }

        void apply(float[][] states) {
            float[][] keys = new float[states.length][], values = new float[states.length][];
            for (int i = 0; i < states.length; i++) {
                keys[i] = key.apply(states[i]);
                values[i] = value.apply(states[i]);
            }
            for (int i = 0; i < states.length; i++) {
                float[] joined = attention(query.apply(states[i]), keys, values);
                float[] hidden = projection.apply(joined);
                attentionNorm.apply(hidden, states[i]);
                float[] intermediate = expand.apply(hidden);
                for (int j = 0; j < intermediate.length; j++) {
                    double x = intermediate[j];
                    intermediate[j] = (float)(0.5 * x * (1 + Math.tanh(0.79788456 * x * (1 + 0.044715 * x * x))));
                }
                states[i] = reduce.apply(intermediate);
                outputNorm.apply(states[i], hidden);
            }
        }

        private static float[] attention(float[] query, float[][] keys, float[][] values) {
            float[] result = new float[WIDTH];
            double[] scores = new double[keys.length];
            for (int start = 0; start < WIDTH; start += HEAD) {
                double max = Double.NEGATIVE_INFINITY, total = 0;
                for (int i = 0; i < keys.length; i++) {
                    double sum = 0;
                    for (int j = start; j < start + HEAD; j++) sum += query[j] * keys[i][j];
                    scores[i] = sum / Math.sqrt(HEAD);
                    max = Math.max(max, scores[i]);
                }
                for (int i = 0; i < scores.length; i++) {
                    scores[i] = Math.exp(scores[i] - max);
                    total += scores[i];
                }
                for (int i = 0; i < scores.length; i++) {
                    float fraction = (float)(scores[i] / total);
                    for (int j = start; j < start + HEAD; j++) result[j] += fraction * values[i][j];
                }
            }
            return result;
        }
    }
}
