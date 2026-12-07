
/* HOME PAGE */

const startButton = document.getElementById("startButton");

if (startButton) {
    startButton.addEventListener("click", function () {
        window.location.href = "/login";
    });
}


/* DELETE CONFIRMATION */

const deleteForms = document.querySelectorAll(".delete-form");

deleteForms.forEach(function (form) {

    form.addEventListener("submit", function (event) {

        const confirmed = confirm(
            "Are you sure you want to delete this item? This action cannot be undone."
        );

        if (!confirmed) {
            event.preventDefault();
        }

    });

});


/* AI SUMMARY INTERACTIONS */

const summaryForm = document.getElementById("summaryForm");
const generateButton = document.getElementById("generateButton");
const loadingMessage = document.getElementById("loadingMessage");

if (summaryForm && generateButton && loadingMessage) {

    summaryForm.addEventListener("submit", function () {

        generateButton.disabled = true;
        generateButton.textContent = "Generating...";

        loadingMessage.hidden = false;

    });

}


const copyButtons = document.querySelectorAll(
    ".copy-summary-button"
);

copyButtons.forEach(function (button) {

    button.addEventListener("click", async function () {

        const targetId = button.dataset.target;
        const target = document.getElementById(targetId);

        if (!target) return;

        const summaryText = target.textContent.trim();

        try {

            await navigator.clipboard.writeText(summaryText);

            button.textContent = "Copied!";

            setTimeout(function () {
                button.textContent = "Copy Summary";
            }, 2000);

        } catch (error) {

            button.textContent = "Copy failed";

        }

    });

});


/* AI ASSISTANT INTERACTIONS */

const materialSelect =
    document.getElementById("materialSelect");

if (materialSelect) {

    materialSelect.addEventListener("change", function () {

        if (this.value) {
            window.location.href = this.value;
        }

    });

}


const chatMessages =
    document.getElementById("chatMessages");

if (chatMessages) {

    chatMessages.scrollTop = chatMessages.scrollHeight;

}


const chatQuestion =
    document.getElementById("chatQuestion");

const quickPrompts =
    document.querySelectorAll(".quick-prompt");

quickPrompts.forEach(function (button) {

    button.addEventListener("click", function () {

        if (chatQuestion) {

            chatQuestion.value = button.dataset.prompt;
            chatQuestion.focus();

        }

    });

});


const chatForm =
    document.getElementById("chatForm");

const sendMessageButton =
    document.getElementById("sendMessageButton");

const chatLoading =
    document.getElementById("chatLoading");

if (chatForm && sendMessageButton && chatLoading) {

    chatForm.addEventListener("submit", function () {

        sendMessageButton.disabled = true;
        sendMessageButton.textContent = "Thinking...";
        chatLoading.hidden = false;

    });

}


/* QUIZ GENERATOR INTERACTIONS */

const quizGeneratorForm =
    document.getElementById("quizGeneratorForm");

const generateQuizButton =
    document.getElementById("generateQuizButton");

const quizLoading =
    document.getElementById("quizLoading");

if (quizGeneratorForm && generateQuizButton && quizLoading) {

    quizGeneratorForm.addEventListener(
        "submit", async function (event) {

            event.preventDefault();

            if (generateQuizButton.disabled) return;

            const progressBar =
                document.getElementById("generationBar");

            const progressPercent =
                document.getElementById("generationPercent");

            const progressStatus =
                document.getElementById("generationStatus");

            if (!progressBar ||
                !progressPercent ||
                !progressStatus) {

                alert("Progress elements are missing.");
                return;

            }

            const formData = new FormData(quizGeneratorForm);

            generateQuizButton.disabled = true;

            generateQuizButton.textContent =
                "Generating Quiz...";

            quizLoading.hidden = false;

            let progress = 5;

            function updateGenerationProgress() {

                progressBar.style.width =
                    progress + "%";

                progressPercent.textContent =
                    Math.floor(progress) + "%";

                if (progress < 25) {

                    progressStatus.textContent =
                        "Preparing your document...";

                } else if (progress < 55) {

                    progressStatus.textContent =
                        "Processing AI request...";

                } else if (progress < 90) {

                    progressStatus.textContent =
                        "Waiting for AI-generated questions...";

                } else {

                    progressStatus.textContent =
                        "Waiting for Gemini to respond...";

                }

            }

            updateGenerationProgress();

            const progressTimer = setInterval(function () {

                if (progress < 30) {
                    progress += 2;
                } else if (progress < 60) {
                    progress += 1;
                } else {
                    progress += 0.5;
                }

                progress = Math.min(progress, 95);

                updateGenerationProgress();

            }, 400);

            let succeeded = false;

            try {

                const response = await fetch(
                    quizGeneratorForm.action,
                    {
                        method: "POST",
                        body: formData,
                        credentials: "same-origin"
                    }
                );

                const resultPath =
                    new URL(response.url).pathname;

                if (
                    response.ok &&
                    /^\/quizzes\/\d+\/?$/.test(resultPath)
                ) {

                    succeeded = true;

                    progressBar.style.width = "100%";

                    progressPercent.textContent = "100%";

                    progressStatus.textContent =
                        "Quiz generated successfully!";

                    setTimeout(function () {

                        window.location.href = response.url;

                    }, 700);

                } else if (resultPath === "/login") {

                    window.location.href = "/login";

                } else {

                    progressStatus.textContent =
                        "Quiz generation failed. Please try again.";

                }

            } catch (error) {

                console.error("Quiz error:", error);

                progressStatus.textContent =
                    "Connection error. Please try again.";

            } finally {

                clearInterval(progressTimer);

                if (!succeeded) {

                    generateQuizButton.disabled = false;

                    generateQuizButton.textContent =
                        "Try Again";

                }

            }

        }
    );

}


/* QUIZ ANSWER PROGRESS */

const takeQuizForm =
    document.getElementById("takeQuizForm");

if (takeQuizForm) {

    const quizQuestions =
        takeQuizForm.querySelectorAll(".quiz-question");

    const quizProgressBar =
        document.getElementById("quizProgressBar");

    const quizProgressText =
        document.getElementById("quizProgressText");

    function updateQuizProgress() {

        let answered = 0;

        quizQuestions.forEach(function (question) {

            const options =
                question.querySelectorAll(".quiz-option");

            options.forEach(function (option) {

                option.classList.remove("selected");

            });

            const selected =
                question.querySelector("input:checked");

            if (selected) {

                answered++;

                const selectedOption =
                    selected.closest(".quiz-option");

                if (selectedOption) {
                    selectedOption.classList.add("selected");
                }

            }

        });

        const total = quizQuestions.length;

        const percentage = total
            ? Math.round(answered / total * 100)
            : 0;

        if (quizProgressBar) {

            quizProgressBar.style.width =
                percentage + "%";

        }

        if (quizProgressText) {

            quizProgressText.textContent =
                answered + " / " + total +
                " Answered (" + percentage + "%)";

        }

    }

    takeQuizForm.addEventListener(
        "change", updateQuizProgress
    );

    takeQuizForm.addEventListener(
        "submit", function (event) {

            const confirmed = confirm(
                "Are you sure you want to finish your quiz?"
            );

            if (!confirmed) {
                event.preventDefault();
            }

        }
    );

    updateQuizProgress();

}
