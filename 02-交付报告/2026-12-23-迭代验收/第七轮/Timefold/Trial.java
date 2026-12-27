import ai.timefold.solver.core.api.domain.entity.PlanningEntity;
import ai.timefold.solver.core.api.domain.solution.PlanningEntityCollectionProperty;
import ai.timefold.solver.core.api.domain.solution.PlanningScore;
import ai.timefold.solver.core.api.domain.solution.PlanningSolution;
import ai.timefold.solver.core.api.domain.solution.ProblemFactCollectionProperty;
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
import java.time.LocalTime;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.IntStream;

public class Trial {
    record Closure(LocalDate date, String room, int from, int to) {}

    @PlanningEntity
    public static class Lesson {
        LocalDate date;
        String room;
        String teacher;
        int start;
        int end;
        @PlanningVariable(valueRangeProviderRefs = "offsets")
        Integer offset;

        public Lesson() {}

        Lesson(LocalDate date, int start, int end) {
            this.date = date;
            this.start = start;
            this.end = end;
            this.room = "R";
            this.teacher = "T";
        }
    }

    @PlanningSolution
    public static class Series {
        @ValueRangeProvider(id = "offsets")
        @ProblemFactCollectionProperty
        List<Integer> offsets = IntStream.rangeClosed(-12, 12).map(i -> 15 * i).boxed().toList();
        @ProblemFactCollectionProperty
        List<Closure> closures = List.of(
            new Closure(LocalDate.of(2026, 10, 5), "R", 360, 630),
            new Closure(LocalDate.of(2026, 10, 12), "R", 540, 810),
            new Closure(LocalDate.of(2026, 10, 26), "R", 300, 900));
        @PlanningEntityCollectionProperty
        List<Lesson> lessons = new ArrayList<>();
        @PlanningScore(bendableHardLevelsSize = 1, bendableSoftLevelsSize = 4)
        BendableScore score;
    }

    public static class Objective implements EasyScoreCalculator<Series, BendableScore> {
        @Override
        public BendableScore calculateScore(Series series) {
            int conflicts = 0, moved = 0, maximum = 0, total = 0, switches = 0;
            Integer prev = null;
            for (var lesson : series.lessons) {
                Integer delta = lesson.offset;
                if (delta != null) {
                    int from = lesson.start + delta, to = lesson.end + delta;
                    if (from < 0 || to > 1440) conflicts++;
                    for (var block : series.closures) {
                        if (lesson.date.equals(block.date) && lesson.room.equals(block.room)
                                && from < block.to && to > block.from) conflicts++;
                    }
                    if (delta != 0) moved++;
                    maximum = Math.max(maximum, Math.abs(delta));
                    total += Math.abs(delta);
                    if (prev != null && !delta.equals(prev)) switches++;
                }
                prev = delta;
            }
            return BendableScore.of(new int[]{-conflicts},
                    new int[]{-moved, -maximum, -total, -switches});
        }
    }

    public static void main(String[] args) throws Exception {
        var config = new SolverConfig().withSolutionClass(Series.class).withEntityClasses(Lesson.class)
                .withRandomSeed(7001L).withEasyScoreCalculatorClass(Objective.class)
                .withPhases(new ExhaustiveSearchPhaseConfig()
                        .withExhaustiveSearchType(ExhaustiveSearchType.BRUTE_FORCE));
        var factory = SolverFactory.<Series>create(config);
        System.err.println("Engine " + SolverFactory.class.getProtectionDomain().getCodeSource().getLocation().getPath().replaceAll(".*/", ""));
        System.err.println("JDK " + Runtime.version() + " BRUTE_FORCE seed 7001");
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        System.out.println("case\tweek\tdate\troom\tteacher\tfromMinute\ttoMinute\tdelta\tfeasible\tscore");
        String line;
        while ((line = reader.readLine()) != null) {
            String[] f = line.split("\t");
            if (f.length != 5) throw new IllegalArgumentException("Expect id, date, weeks, start, end");
            int id = Integer.parseInt(f[0]), weeks = Integer.parseInt(f[2]);
            LocalDate first = LocalDate.parse(f[1]);
            int start = LocalTime.parse(f[3]).toSecondOfDay() / 60;
            int end = LocalTime.parse(f[4]).toSecondOfDay() / 60;
            if (weeks < 1 || weeks > 3 || start >= end) throw new IllegalArgumentException("Unsupported case");
            var problem = new Series();
            for (int i = 0; i < weeks; i++) problem.lessons.add(new Lesson(first.plusWeeks(i), start, end));
            Series best = factory.buildSolver().solve(problem);
            for (int i = 0; i < best.lessons.size(); i++) {
                Lesson l = best.lessons.get(i);
                System.out.printf("%d\t%d\t%s\t%s\t%s\t%d\t%d\t%d\t%b\t%s%n",
                        id, i + 1, l.date, l.room, l.teacher, l.start + l.offset, l.end + l.offset,
                        l.offset, best.score.isFeasible(), best.score);
            }
        }
    }
}
