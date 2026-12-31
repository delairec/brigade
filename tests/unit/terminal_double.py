class TerminalDouble:
    def __init__(self, *answers: str | None):
        self.answers = list(answers)
        self.questions = []

    def ask(self, question: str) -> str | None:
        self.questions.append(question)
        return self.answers.pop(0)
