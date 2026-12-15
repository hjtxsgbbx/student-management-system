package com.example.sms.results;

import com.example.sms.ApiTestSupport;
import com.example.sms.common.ApiException;
import com.example.sms.domain.ScoreRow;
import com.example.sms.domain.Scoresheet;
import com.example.sms.results.ResultPublication.ComponentRow;
import com.example.sms.results.ResultPublication.Weights;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class PublicationRulesTest extends ApiTestSupport {
    private static final Weights ALL = new Weights(25, 25, 50);
    private static final BigDecimal MARK = new BigDecimal("80.1");

    @Test void weightsMustAllBeWholePercentagesAddingUpToOneHundred() {
        for (Weights invalid : List.of(new Weights(null, 0, 100), new Weights(100, null, 0),
                new Weights(0, 100, null), new Weights(-1, 0, 101), new Weights(0, 101, 0),
                new Weights(0, 0, 101), new Weights(1, 99, 1))) {
            assertThatThrownBy(invalid::validate).isInstanceOf(ApiException.class);
        }
        for (BigDecimal bad : new BigDecimal[]{null, new BigDecimal("-1"), new BigDecimal("100.1"),
                new BigDecimal("99.5")}) {
            var percentages = new ComponentController.Percentages(bad, BigDecimal.ZERO, BigDecimal.ONE);
            assertThatThrownBy(percentages::checked).isInstanceOf(ApiException.class);
        }
        ALL.validate();
    }

    @Test void zeroWeightAllowsAnEmptyCellAndOnlyTheFinalTotalRounds() {
        var empty = new ComponentRow("s", "REGULAR", null, null, MARK);
        assertThat(empty.total(ALL)).isNull();
        assertThat(empty.total(new Weights(0, 0, 100))).isEqualByComparingTo(MARK);
        assertThat(new ComponentRow("s", "REGULAR", MARK, null, MARK).total(ALL)).isNull();
        assertThat(new ComponentRow("s", "REGULAR", MARK, MARK, null).total(ALL)).isNull();
        assertThat(new ComponentRow("s", "REGULAR", MARK, MARK, null).total(new Weights(50, 50, 0)))
                .isEqualByComparingTo(MARK);
        assertThat(new ComponentRow("s", "REGULAR", MARK, MARK, BigDecimal.ZERO).total(ALL))
                .isEqualByComparingTo("40.1");
    }

    @Test void anExemptionCannotContainAnExamMarkEvenWhenItIsZero() {
        for (String status : List.of("DEFERRED", "ABSENT")) {
            assertThat(new ComponentRow("s", status, MARK, MARK, null).total(ALL)).isNull();
            var invalid = new ComponentRow("s", status, MARK, MARK, BigDecimal.ZERO);
            assertThatThrownBy(() -> invalid.total(ALL)).isInstanceOf(ApiException.class);
        }
        var invalid = new ComponentRow("s", "OTHER", MARK, MARK, MARK);
        assertThatThrownBy(() -> invalid.total(ALL)).isInstanceOf(ApiException.class);
    }

    @Test void publicationChecksMissingComponentRowsAndRecomputesStoredTotal() {
        var publication = new ResultPublication(jdbc);
        var sheet = new Scoresheet();
        sheet.setScoresheetId("test-sheet");
        var row = new ScoreRow();
        row.setStudentId("s");
        var roster = List.of(row);
        jdbc.update("""
                INSERT INTO result_scheme(scoresheet_id,practice_pct,routine_pct,exam_pct,revision,saved_by,saved_at)
                VALUES ('test-sheet',25,25,50,1,'t_01',CURRENT_TIMESTAMP)
                """);
        assertThatThrownBy(() -> publication.validate(sheet, roster)).isInstanceOf(ApiException.class);
        jdbc.update("""
                INSERT INTO result_component(scoresheet_id,student_id,exam_state,practice_score,routine_score,exam_score)
                VALUES ('test-sheet','s','REGULAR',80,80,80)
                """);
        assertThatThrownBy(() -> publication.validate(sheet, roster)).isInstanceOf(ApiException.class);
        row.setScore(MARK);
        assertThatThrownBy(() -> publication.validate(sheet, roster)).isInstanceOf(ApiException.class);
        row.setScore(new BigDecimal("80"));
        assertThat(publication.validate(sheet, roster)).isEmpty();
        jdbc.update("UPDATE result_component SET exam_state='ABSENT',exam_score=NULL WHERE scoresheet_id='test-sheet'");
        assertThatThrownBy(() -> publication.validate(sheet, roster)).isInstanceOf(ApiException.class);
        row.setScore(null);
        assertThat(publication.validate(sheet, roster)).containsExactly("s");
    }
}
