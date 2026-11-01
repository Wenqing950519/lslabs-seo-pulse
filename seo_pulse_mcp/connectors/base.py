from abc import ABC, abstractmethod


class GSCConnector(ABC):
    @abstractmethod
    def list_sites(self) -> list[dict]: ...

    @abstractmethod
    def query(self, start_date: str, end_date: str, dimensions: list[str],
              filters: dict | None = None) -> list[dict]: ...


class GA4Connector(ABC):
    @abstractmethod
    def report(self, start_date: str, end_date: str) -> list[dict]: ...

    def report_with_metadata(self, start_date: str, end_date: str) -> dict:
        """Legacy/fixture adapters cannot establish Google report quality."""
        return {"rows": self.report(start_date, end_date),
                "metadata": {"available": False, "pages": []}}

    def list_properties(self) -> list[dict]:
        raise NotImplementedError
