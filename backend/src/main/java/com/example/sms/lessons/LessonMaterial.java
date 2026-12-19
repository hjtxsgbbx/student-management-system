package com.example.sms.lessons;

import com.example.sms.common.ApiException;
import com.example.sms.common.ValidationEx;
import java.util.List;
import org.springframework.http.HttpStatus;

/** Two linked questions. Only a teacher ever receives a full lesson document before trying it. */
record LessonMaterial(String goal, String example, String prerequisite, String catchUp,
                      List<Question> questions, String assignment, String rubric, Integer dueDays) {
    record Question(String prompt, String a, String b, String answer, String explanation) {
        Question checked(boolean publish) {
            String key = clean(answer, "正确选项", 1, publish);
            if (!key.isEmpty()) choice(key);
            Question q = new Question(clean(prompt,"问题",500,publish), clean(a,"选项 A",240,publish),
                    clean(b,"选项 B",240,publish), key, clean(explanation,"解析",800,publish));
            if (publish && q.a.equals(q.b)) throw invalid("两个选项不能相同");
            return q;
        }

        Question forStudent(boolean tried) {
            return tried ? this : new Question(prompt, a, b, null, null);
        }

        boolean sameQuestion(Question other) {
            return prompt.equals(other.prompt) && a.equals(other.a) && b.equals(other.b) && answer.equals(other.answer);
        }
    }

    LessonMaterial checked(boolean publish) {
        if (questions == null || questions.size()!=2 || questions.get(0)==null || questions.get(1)==null) {
            throw invalid("请设置一道自测题和一道换情境练习");
        }
        var pair = questions.stream().map(q -> q.checked(publish)).toList();
        if (publish && pair.get(0).prompt.equals(pair.get(1).prompt)) throw invalid("请为练习题换一个情境");
        if (dueDays != null && (dueDays<0 || dueDays>365)) throw invalid("交作业时间须在本节课当天至课后 365 天内");
        String work = clean(assignment,"作业要求",1000,false);
        String criteria = clean(rubric,"评价标准",600,publish && !work.isEmpty());
        if (publish && work.isEmpty() && (dueDays!=null || !criteria.isEmpty())) throw invalid("请先填写作业要求");
        return new LessonMaterial(clean(goal,"本课目标",120,publish),clean(example,"例子或材料",3000,publish),
                clean(prerequisite,"课前基础",400,false),clean(catchUp,"补学说明",400,false),
                pair,work,criteria,dueDays);
    }

    LessonMaterial forStudent(List<LessonStudy.Answer> answers) {
        return new LessonMaterial(goal,example,prerequisite,catchUp,
                List.of(questions.get(0).forStudent(answers.get(0).tries()>0),
                        questions.get(1).forStudent(answers.get(1).tries()>0)),assignment,rubric,dueDays);
    }

    boolean sameTasks(LessonMaterial other) {
        return questions.get(0).sameQuestion(other.questions.get(0))
                && questions.get(1).sameQuestion(other.questions.get(1))
                && assignment.equals(other.assignment) && rubric.equals(other.rubric);
    }

    static String clean(String value, String label, int max, boolean required) {
        String clean = value == null ? "" : value.strip();
        if (required && clean.isEmpty()) throw invalid("请填写" + label);
        if (clean.length()>max) throw invalid(label + "最多 " + max + " 个字符");
        return clean;
    }

    static void choice(String value) {
        if (!"A".equals(value) && !"B".equals(value)) throw invalid("请选择 A 或 B");
    }

    static ApiException invalid(String message) {
        return ValidationEx.field("lesson", null, message);
    }

    static ApiException conflict(String message) {
        return ApiException.of(HttpStatus.CONFLICT,"LESSON_CHANGED",message);
    }

    static ApiException missing() {
        return ApiException.of(HttpStatus.NOT_FOUND,"LESSON_UNAVAILABLE","本次课还未发布学习内容，或课次已取消");
    }
}
