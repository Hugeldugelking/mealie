import re

from sqlalchemy import Select
from sqlalchemy.orm import Session
from text_unidecode import unidecode

from ...db.models._model_base import NORMALIZE_PUNCTUATION, SqlAlchemyBase
from .._mealie import MealieModel, SearchToken, SearchType


class SearchFilter:
    """
    0. the search is always tokenized; on postgres each non-literal token is also matched fuzzily
    1. take search string and do a little pre-normalization
    2. look for internal quoted strings and keep them together as "literal" parts of the search
    3. remove special characters from each non-literal search string
    """

    punctuation = NORMALIZE_PUNCTUATION
    quoted_regex = re.compile(r"""(["'])(?:(?=(\\?))\2.)*?\1""")
    remove_quotes_regex = re.compile(r"""['"](.*)['"]""")

    @classmethod
    def _normalize_search(cls, search: str, normalize_characters: bool) -> str:
        search = search.translate(str.maketrans(cls.punctuation, " " * len(cls.punctuation)))

        if normalize_characters:
            search = unidecode(search).lower().strip()
        else:
            search = search.strip()

        return search

    @classmethod
    def _build_search_list(cls, search: str) -> list[SearchToken]:
        if cls.quoted_regex.search(search):
            # all quoted strings
            quoted_search_list = [match.group() for match in cls.quoted_regex.finditer(search)]

            # remove outer quotes
            quoted_search_list = [cls.remove_quotes_regex.sub("\\1", x) for x in quoted_search_list]

            # punctuation->spaces for splitting, but only on unquoted strings
            search = cls.quoted_regex.sub("", search)  # remove all quoted strings, leaving just non-quoted
            search = search.translate(str.maketrans(cls.punctuation, " " * len(cls.punctuation)))

            # all unquoted strings
            unquoted_search_list = search.split()
            search_list = [SearchToken(x, literal=True) for x in quoted_search_list]
            search_list += [SearchToken(x) for x in unquoted_search_list]
        else:
            search_list = [
                SearchToken(x)
                for x in search.translate(str.maketrans(cls.punctuation, " " * len(cls.punctuation))).split()
            ]

        # remove padding whitespace inside quotes
        return [token._replace(value=token.value.strip()) for token in search_list]

    def __init__(self, session: Session, search: str, normalize_characters: bool = False) -> None:
        if session.get_bind().name == "postgresql":
            self.search_type = SearchType.fuzzy
        else:
            self.search_type = SearchType.tokenized

        self.session = session
        self.search = self._normalize_search(search, normalize_characters)
        self.search_list = self._build_search_list(self.search)

    def filter_query_by_search(self, query: Select, schema: type[MealieModel], model: type[SqlAlchemyBase]) -> Select:
        return schema.filter_search_query(model, query, self.session, self.search_type, self.search, self.search_list)
