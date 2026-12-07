from ai_service import generate_summary, answer_question

# Sample course material for testing
content = """
Veritabanı yönetim sistemlerinde işlemler transaction
olarak adlandırılır.

COMMIT komutu yapılan değişiklikleri kalıcı hale getirir.

ROLLBACK komutu yapılan değişiklikleri geri alır.

SQL, ilişkisel veritabanlarında veri yönetimi için
kullanılan bir sorgulama dilidir.
"""

# Test Turkish summary
print("Testing Turkish summary...")

summary = generate_summary(content, language="Turkish")

assert summary.strip(), "Summary is empty"

print(summary)

# Test document-based question answering
print("\nTesting Turkish question answering...")

question = "ROLLBACK komutu ne işe yarar?"

answer = answer_question(
    content,
    question,
    language="Turkish"
)

assert answer.strip(), "Answer is empty"

print(answer)

print("\nBasic response tests completed.")