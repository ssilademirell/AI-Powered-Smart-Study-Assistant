def main():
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

    # Test follow-up question with conversation history
    print("\nTesting follow-up question...")

    history = f"Student: {question}\nAssistant: {answer}"

    follow_up_question = "Peki COMMIT komutundan farkı nedir?"

    follow_up_answer = answer_question(
        content,
        follow_up_question,
        language="Turkish",
        history=history
    )

    assert follow_up_answer.strip(), "Follow-up answer is empty"

    print(follow_up_answer)

    # Test a question outside the course material
    print("\nTesting out-of-document question...")

    outside_question = "Bu dersin öğretmeninin adı nedir?"

    outside_answer = answer_question(
        content,
        outside_question,
        language="Turkish"
    )

    assert outside_answer.strip(), "Answer is empty"

    print(outside_answer)

    print("\nAll response tests completed.")


if __name__ == "__main__":
    main()