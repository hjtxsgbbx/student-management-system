package com.example.sms.course;

import com.example.sms.auth.AuthContext;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import org.hibernate.validator.constraints.CodePointLength;
import java.util.Map;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class CoverController {
    private final CoverCatalog catalog;
    private final CourseService courses;

    public CoverController(CoverCatalog catalog, CourseService courses) {
        this.catalog = catalog;
        this.courses = courses;
    }

    record Title(@NotBlank @CodePointLength(max=CourseName.MAX_CODE_POINTS) String name) {
        Title { name = CourseName.trim(name); }
    }
    record Change(@NotBlank @Size(max=64) String coverKey, @NotNull @Min(0) Integer coverRevision) {}

    @PostMapping("/api/course-covers/suggest")
    public CoverCatalog.Suggestions suggest(@Valid @RequestBody Title input) {
        AuthContext.requireDirectoryStaff();
        return catalog.suggest(input.name());
    }

    @PutMapping("/api/teacher/courses/{courseId}/cover")
    public Map<String, Object> save(@PathVariable String courseId, @Valid @RequestBody Change change) {
        return courses.updateCover(AuthContext.requireTeacher().userId(), courseId,
                change.coverKey(), change.coverRevision());
    }
}
