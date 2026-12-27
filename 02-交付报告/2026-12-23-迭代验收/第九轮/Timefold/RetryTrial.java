import ai.timefold.solver.core.api.domain.entity.PlanningEntity;
import ai.timefold.solver.core.api.domain.solution.PlanningEntityCollectionProperty;
import ai.timefold.solver.core.api.domain.solution.PlanningScore;
import ai.timefold.solver.core.api.domain.solution.PlanningSolution;
import ai.timefold.solver.core.api.domain.valuerange.ValueRangeProvider;
import ai.timefold.solver.core.api.domain.variable.PlanningVariable;
import ai.timefold.solver.core.api.score.buildin.bendable.BendableScore;
import ai.timefold.solver.core.api.score.calculator.EasyScoreCalculator;
import ai.timefold.solver.core.api.solver.SolverFactory;
import ai.timefold.solver.core.config.exhaustivesearch.ExhaustiveSearchPhaseConfig;
import ai.timefold.solver.core.config.exhaustivesearch.ExhaustiveSearchType;
import ai.timefold.solver.core.config.solver.SolverConfig;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.IntStream;

public class RetryTrial {
    static final int MAX_WEEKS = 52;
    static final int SOFT_LEVELS = 2 + MAX_WEEKS;
    static final List<Integer> WINDOW = IntStream.rangeClosed(-12, 12).map(i -> 15 * i).boxed().toList();
    static final List<Integer> KEEP = List.of(0);

    record Interval(int from, int to) {
        Interval {
            if (from < 0 || to <= from || to > 1440) throw new IllegalArgumentException("Bad closure");
        }
    }

    // A single room, one class each week. No classroom or date reassignment.
    record Problem(LocalDate day, int original, int minutes, LocalDate today, int now, List<Interval> closures) {
        boolean overlaps(int start) {
            for (var blocked : closures) {
                if (start < blocked.to && start + minutes > blocked.from) return true;
            }
            return false;
        }

        boolean allowed(int start) {
            return start >= 0 && start + minutes <= 1439 && !overlaps(start)
                    && (day.isAfter(today) || (day.equals(today) && start > now));
        }
    }

    @PlanningEntity
    public static class Week {
        Problem problem;
        @ValueRangeProvider(id = "offsets")
        List<Integer> offsets;
        @PlanningVariable(valueRangeProviderRefs = "offsets")
        Integer delta;

        public Week() {}

        Week(Problem problem) {
            this.problem = problem;
            offsets = problem.overlaps(problem.original) ? WINDOW : KEEP;
        }
    }

    @PlanningSolution
    public static class Plan {
        @PlanningEntityCollectionProperty
        List<Week> weeks = new ArrayList<>();
        @PlanningScore(bendableHardLevelsSize = 1, bendableSoftLevelsSize = SOFT_LEVELS)
        BendableScore score;
    }

    public static class Criteria implements EasyScoreCalculator<Plan, BendableScore> {
        @Override
        public BendableScore calculateScore(Plan plan) {
            int invalid = 0;
            int[] soft = new int[SOFT_LEVELS];
            int previous = 0;
            boolean consecutive = false;
            for (int index = 0; index < plan.weeks.size(); ++index) {
                Week w = plan.weeks.get(index);
                if (w.delta == null) {
                    consecutive = false;
                    continue;
                }
                int start = w.problem.original + w.delta;
                if (!w.problem.allowed(start)) ++invalid;
                soft[0] -= Math.abs(w.delta);
                if (consecutive && start != previous) --soft[1];
                soft[index + 2] = -start;
                previous = start;
                consecutive = true;
            }
            return BendableScore.of(new int[]{-invalid}, soft);
        }
    }

    static int number(String field) {
        return Integer.parseInt(field);
    }

    static Plan readCase(String header, BufferedReader reader) throws Exception {
        String[] fields = header.split("\t");
        int weeks = number(fields[0]), duration = number(fields[1]), now = number(fields[3]);
        LocalDate today = LocalDate.parse(fields[2]);
        if (weeks < 2 || weeks > MAX_WEEKS || duration < 1 || now < 0 || now > 1439) {
            throw new IllegalArgumentException("Bad series");
        }
        Plan input = new Plan();
        for (int i = 0; i < weeks; ++i) {
            String[] lesson = reader.readLine().split("\t");
            List<Interval> closures = new ArrayList<>();
            for (int j = 2; j < lesson.length; j += 2) {
                closures.add(new Interval(number(lesson[j]), number(lesson[j + 1])));
            }
            var day = LocalDate.parse(lesson[0]);
            var original = number(lesson[1]);
            if (original < 0 || original + duration > 1439
                    || (i > 0 && !day.equals(input.weeks.get(i - 1).problem.day.plusWeeks(1)))) {
                throw new IllegalArgumentException("Bad original date or start");
            }
            input.weeks.add(new Week(new Problem(day, original, duration, today, now, List.copyOf(closures))));
        }
        return input;
    }

    public static void main(String[] args) throws Exception {
        var config = new SolverConfig().withSolutionClass(Plan.class).withEntityClasses(Week.class)
                .withRandomSeed(9001L).withEasyScoreCalculatorClass(Criteria.class)
                .withPhases(new ExhaustiveSearchPhaseConfig()
                        .withExhaustiveSearchType(ExhaustiveSearchType.BRUTE_FORCE));
        var factory = SolverFactory.<Plan>create(config);
        System.err.println("Engine " + SolverFactory.class.getProtectionDomain().getCodeSource()
                .getLocation().getPath().replaceAll(".*/", ""));
        System.err.println("JDK " + Runtime.version() + " BRUTE_FORCE seed 9001");
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        System.out.println("trial\tfeasible\tinvalid\tminutes\tswitches\tstarts");
        String header;
        int index = 0;
        while ((header = reader.readLine()) != null) {
            var input = readCase(header, reader);
            var answer = factory.buildSolver().solve(input);
            var score = answer.score;
            var starts = answer.weeks.stream().map(w -> Integer.toString(w.problem.original + w.delta)).toList();
            System.out.printf("%d\t%b\t%d\t%d\t%d\t%s%n", ++index, score.isFeasible(),
                    -score.hardScore(0), -score.softScore(0), -score.softScore(1), String.join(",", starts));
        }
    }
}
