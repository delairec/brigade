CHANNELS = ((1, 0.2126), (3, 0.7152), (5, 0.0722))
LINEAR_LIMIT = 0.03928


def _measure_luminance(colour: str) -> float:
    luminance = 0.0
    for start, weight in CHANNELS:
        channel = int(colour[start : start + 2], 16) / 255
        linear = channel / 12.92 if channel <= LINEAR_LIMIT else ((channel + 0.055) / 1.055) ** 2.4
        luminance += weight * linear
    return luminance


def measure_contrast(text: str, background: str) -> float:
    lighter, darker = sorted((_measure_luminance(text), _measure_luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)
