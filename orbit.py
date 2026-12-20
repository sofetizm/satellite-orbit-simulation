from bisect import bisect_right
from dataclasses import dataclass
from math import atan2, cos, hypot, isfinite, pi, radians, sin, sqrt, tau


@dataclass(frozen=True)
class Vector:
    x: float
    y: float

    def __add__(self, other):
        return Vector(self.x + other.x, self.y + other.y)

    def __sub__(self, other):
        return Vector(self.x - other.x, self.y - other.y)

    def __mul__(self, scalar):
        return Vector(self.x * scalar, self.y * scalar)

    def dot(self, other):
        return self.x * other.x + self.y * other.y

    def cross(self, other):
        return self.x * other.y - self.y * other.x

    @property
    def length(self):
        return hypot(self.x, self.y)

    def perpendicular(self):
        return Vector(-self.y, self.x)


@dataclass(frozen=True)
class State:
    position: Vector
    velocity: Vector


def eccentric_anomaly(mean, eccentricity):
    mean = (mean + pi) % tau - pi
    lower, upper = mean - eccentricity, mean + eccentricity
    for _ in range(48):
        middle = (lower + upper) * 0.5
        if middle - eccentricity * sin(middle) < mean:
            lower = middle
        else:
            upper = middle
    return (lower + upper) * 0.5


class Orbit:
    def __init__(self, focus, mu, start, phase=0.0):
        self.focus = focus
        self.start = start
        self.phase = phase
        relative = start.position - focus
        velocity = start.velocity
        radius = relative.length
        speed_squared = velocity.dot(velocity)
        energy = speed_squared / 2 - mu / radius
        self.angular_momentum = relative.cross(velocity)
        if energy >= 0 or self.angular_momentum <= 0:
            raise ValueError('Ожидалась замкнутая орбита против часовой стрелки.')

        self.major = -mu / (2 * energy)
        eccentricity_vector = (
            relative * (speed_squared - mu / radius) - velocity * relative.dot(velocity)
        ) * (1 / mu)
        self.eccentricity = eccentricity_vector.length
        if self.eccentricity < 1e-12:
            self.eccentricity = 0.0
            self.along = relative * (1 / radius)
        else:
            self.along = eccentricity_vector * (1 / self.eccentricity)
        self.across = self.along.perpendicular()
        self.minor = self.angular_momentum / sqrt(mu * self.major) * self.major
        self.mean_motion = sqrt(mu / self.major ** 3)
        initial = atan2(
            relative.dot(self.across) / self.minor,
            relative.dot(self.along) / self.major + self.eccentricity,
        )
        self.mean_at_start = initial - self.eccentricity * sin(initial)

    def state_at(self, phase):
        if phase == self.phase:
            return self.start
        mean = self.mean_at_start + self.mean_motion * (phase - self.phase)
        angle = eccentric_anomaly(mean, self.eccentricity)
        c, s = cos(angle), sin(angle)
        position = (
            self.focus
            + self.along * (self.major * (c - self.eccentricity))
            + self.across * (self.minor * s)
        )
        rate = self.mean_motion / (1 - self.eccentricity * c)
        velocity = self.along * (-self.major * s * rate) + self.across * (self.minor * c * rate)
        return State(position, velocity)


@dataclass(frozen=True)
class Impulse:
    phase: float
    angle: int
    position: Vector
    delta: Vector
    before: State
    after: State


IMPULSES = (
    (0.13, 30, 0.080),
    (0.30, 125, 0.095),
    (0.48, 215, 0.105),
    (0.67, 315, 0.090),
    (0.85, 75, 0.100),
)


class Simulation:
    def __init__(self, a, b, period):
        if not (isfinite(a) and isfinite(b) and 2 <= a <= 10 and 2 <= b <= 10):
            raise ValueError('Полуоси a и b должны быть от 2 до 10.')
        if not isfinite(period) or period <= 0:
            raise ValueError('Период T должен быть положительным числом.')
        self.a, self.b, self.period = a, b, period
        major, minor = max(a, b), min(a, b)
        offset = sqrt(major ** 2 - minor ** 2)
        self.focus = Vector(offset, 0) if a >= b else Vector(0, offset)
        self.mu = tau ** 2 * major ** 3
        self.initial = Vector(a, 0)
        radius = (self.initial - self.focus).length
        speed = sqrt(self.mu * (2 / radius - 1 / major))
        self.ideal = Orbit(self.focus, self.mu, State(self.initial, Vector(0, speed)))

        segments = [self.ideal]
        events = []
        speed_scale = sqrt(self.mu / major)
        for phase, angle, fraction in IMPULSES:
            before = segments[-1].state_at(phase)
            radial = before.position - self.focus
            distance = radial.length
            escape_margin = sqrt(2 * self.mu / distance) - before.velocity.length
            transverse = radial.cross(before.velocity) / distance
            magnitude = min(fraction * speed_scale, 0.55 * escape_margin, 0.22 * transverse)
            direction = radians(angle)
            delta = Vector(cos(direction), sin(direction)) * magnitude
            after = State(before.position, before.velocity + delta)
            events.append(Impulse(phase, angle, before.position, delta, before, after))
            segments.append(Orbit(self.focus, self.mu, after, phase))

        self.events = tuple(events)
        self.event_phases = tuple(event.phase for event in events)
        self.segments = tuple(segments)

    def state_at(self, phase):
        index = bisect_right(self.event_phases, phase)
        return self.segments[index].state_at(phase)

    def displacement(self, phase):
        return (self.state_at(phase).position - self.ideal.state_at(phase).position).length

    def samples(self, steps=720):
        phases = sorted({i / steps for i in range(steps + 1)} | set(self.event_phases))
        return tuple((phase, self.ideal.state_at(phase).position, self.state_at(phase).position)
                     for phase in phases)
