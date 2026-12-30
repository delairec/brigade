from brigade.profiles.name_program import name_program
from brigade.profiles.shell_call import ShellCommand
from brigade.profiles.verdict_printers import VERDICT_PRINTERS, VerdictPrinter

LONGEST_PROGRAM = 2
PRINTER_OF_PROGRAM = {tuple(program.split()): printer for printer in VERDICT_PRINTERS for program in printer.programs}


def find_verdict_printer(command: ShellCommand) -> VerdictPrinter | None:
    program = name_program(command.words)
    names = (program[:length] for length in range(LONGEST_PROGRAM, 0, -1))
    return next((PRINTER_OF_PROGRAM[name] for name in names if name in PRINTER_OF_PROGRAM), None)
