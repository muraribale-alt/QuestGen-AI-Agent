# QuestGen Agent API Examples

## Generate Questions
```bash
curl -X POST http://localhost:8000/v1/generate-questions \
  -H "Content-Type: application/json" \
  -d '{
    "book_title": "Placement Report ISB",
    "question_header": "MBA Midterm",
    "question_description": "Companies and sectors in the report",
    "user_message": "Generate 5 MCQs on companies and sectors",
    "language": "en",
    "difficulty": "medium",
    "bloom_level": "apply",
    "question_types": ["mcq"],
    "question_count": 5,
    "target_audience": "MBA students",
    "chapter_or_topic": "Placement companies"
  }'
```

## Refine Questions
```bash
curl -X POST http://localhost:8000/v1/refine-questions \
  -H "Content-Type: application/json" \
  -d '{
    "book_title": "Placement Report ISB",
    "instruction": "Make question 2 harder and add 2 analytical questions",
    "previous_output": { "questions": [] }
  }'
```

## Explain Question
```bash
curl -X POST http://localhost:8000/v1/explain-question \
  -H "Content-Type: application/json" \
  -d '{
    "book_title": "Placement Report ISB",
    "question": "Which company is involved in electric mobility?"
  }'
```

## Quiz Mode
```bash
curl -X POST http://localhost:8000/v1/quiz-mode \
  -H "Content-Type: application/json" \
  -d '{
    "book_title": "Placement Report ISB",
    "question_description": "Placement companies and sectors",
    "user_message": "Create a 10-question quiz",
    "quiz_mode": { "shuffle_options": true, "timer_seconds": 900 }
  }'
```
