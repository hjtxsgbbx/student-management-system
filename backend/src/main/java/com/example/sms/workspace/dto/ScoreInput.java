package com.example.sms.workspace.dto;

import com.fasterxml.jackson.annotation.JsonIgnore;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.core.JsonToken;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.JsonDeserializer;
import com.fasterxml.jackson.databind.annotation.JsonDeserialize;
import java.io.IOException;
import java.math.BigDecimal;

/** 只有显式 JSON null 才清空成绩。缺字段、空串和字符串 "null" 均拒绝。 */
@JsonDeserialize(using = ScoreInput.Reader.class)
public record ScoreInput(String studentId, BigDecimal score, @JsonIgnore boolean invalidFormat) {
    public ScoreInput(String studentId, BigDecimal score) {
        this(studentId, score, false);
    }

    /** 0 与未录入不同，88 与 88.0 表示同一成绩。 */
    public boolean differsFrom(BigDecimal previous) {
        return previous == null ? score != null : score == null || previous.compareTo(score) != 0;
    }

    // Preserve the row until the service has checked access and loaded the roster.
    // A malformed value is never a request to clear a mark. Do not round through double.
    static final class Reader extends JsonDeserializer<ScoreInput> {
        @Override
        public ScoreInput deserialize(JsonParser parser, DeserializationContext context) throws IOException {
            if (!parser.isExpectedStartObjectToken()) {
                return (ScoreInput) context.handleUnexpectedToken(ScoreInput.class, parser);
            }
            String student = null;
            BigDecimal score = null;
            boolean present = false;
            boolean invalid = false;
            while (parser.nextToken() == JsonToken.FIELD_NAME) {
                String field = parser.currentName();
                JsonToken value = parser.nextToken();
                if ("studentId".equals(field)) {
                    student = context.readValue(parser, String.class);
                } else if ("score".equals(field)) {
                    if (present) invalid = true;
                    present = true;
                    if (value == JsonToken.VALUE_NULL) continue;
                    if (value.isNumeric() || value == JsonToken.VALUE_STRING) {
                        try {
                            score = new BigDecimal(parser.getText().trim());
                        } catch (NumberFormatException malformed) {
                            invalid = true;
                        }
                    } else {
                        invalid = true;
                        parser.skipChildren();
                    }
                } else {
                    parser.skipChildren();
                }
            }
            return new ScoreInput(student, score, invalid || !present);
        }
    }
}
