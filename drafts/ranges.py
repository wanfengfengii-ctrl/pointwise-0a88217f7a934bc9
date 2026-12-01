from dataclasses import dataclass


class RangeError(ValueError):
    pass


@dataclass(frozen=True)
class TextRange:
    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start

    def shifted(self, delta: int) -> 'TextRange':
        return TextRange(self.start + delta, self.end + delta)


def validate_range(text: str, span: TextRange) -> TextRange:
    if not 0 <= span.start <= span.end <= len(text):
        raise RangeError(f'选区须满足 0 ≤ 起点 ≤ 终点 ≤ {len(text)}')
    return span


def intersect_ranges(first: TextRange, second: TextRange) -> TextRange | None:
    start = max(first.start, second.start)
    end = min(first.end, second.end)
    if start < end:
        return TextRange(start, end)
    return None


def replace_text(text: str, span: TextRange, replacement: str) -> str:
    validate_range(text, span)
    return text[:span.start] + replacement + text[span.end:]
