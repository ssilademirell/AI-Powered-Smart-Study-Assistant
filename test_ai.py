"""Optional live Gemini smoke test. Never called during discovery."""

if __name__ == "__main__":
    from ai_service import generate_ai_response

    print("Testing Gemini AI...")

    question = """
    Explain what Git and GitHub are.
    Provide a short explanation for university students.
    """

    answer = generate_ai_response(question)

    print("\nAI Response:\n")
    print(answer)

    print("\nAI test completed successfully!")
