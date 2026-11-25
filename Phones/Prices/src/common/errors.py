"""The error a stage raises when its input is missing; its command line turns it into an exit."""


class InputError(Exception):
    """A required input (a snapshot, a plan, a parsed file) is missing or not usable."""
