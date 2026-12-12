from restaurantops.events.types import OperationalEvent, TableOccupancyState

__all__ = ["EventProcessor", "OperationalEvent", "TableOccupancyState", "FrameInsight"]


def __getattr__(name: str):
    if name == "EventProcessor":
        from restaurantops.events.processor import EventProcessor

        return EventProcessor
    if name == "FrameInsight":
        from restaurantops.events.processor import FrameInsight

        return FrameInsight
    raise AttributeError(name)
