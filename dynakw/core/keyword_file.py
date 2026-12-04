import os
import re
from typing import List, Iterator, Optional, Tuple, Dict, Any, Union
import logging
from ..keywords.lsdyna_keyword import LSDynaKeyword
from .enums import KeywordType
from ..utils.format_parser import FormatParser
from ..keywords.UNKNOWN import Unknown


class DynaKeywordReader:
    """Main class for reading and writing LS-DYNA keyword files"""

    def __init__(self, filename: str, follow_include: bool = False, debug: bool = False):
        """
        Initializes the LSDynaKeyword object.

        Args:
            filename (str): The path to the LS-DYNA file.
            follow_include (bool): Read include files.
            debug (bool): Whether to print debug statements.
        """
        self.filename = filename
        self._keywords: List[LSDynaKeyword] = []
        self.logger = logging.getLogger(__name__)
        self.format_parser = FormatParser()
        self._keyword_map = LSDynaKeyword.KEYWORD_MAP
        self._include_files: List[str] = []
        self.follow_include = follow_include
        self._keyword_generator: Optional[Iterator[LSDynaKeyword]] = None
        self._fully_parsed: bool = False
        self.debug = debug
        if self.debug:
            self.logger.setLevel(logging.DEBUG)

    def __enter__(self):
        """Allow the class to be used as a context manager."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Write the keywords back to the file on exit."""
        # if exc_type is None:
        #    self.write(self.filename)
        pass

    def _parse_keyword_name(self, line: str, warn:bool=True) -> Tuple[Optional[LSDynaKeyword], str]:
        """Parse a keyword line and return the type and options"""
        line = line.strip()

        # Longest-prefix dispatch lives on the keyword base class, so that
        # introspection resolves a keyword name exactly as reading a file does.
        best_match = LSDynaKeyword.resolve(line)

        if best_match:
            return best_match, line
        else:
            # An unimplemented keyword is not a problem -- ``Unknown`` keeps the
            # block verbatim, and most of the manual is unimplemented.  Only a
            # miss that looks like a registration mistake is worth a warning;
            # the base class decides which is which.
            if warn:
                near_miss = LSDynaKeyword.explain_unresolved(line)
                if near_miss:
                    self.logger.warning(near_miss)
                else:
                    self.logger.debug(f"Unknown keyword: {line}")
            return None, line

    def _parse_keyword_block(self, lines: List[str]) -> LSDynaKeyword:
        """Parse a complete keyword block, ignoring comment lines."""
        if not lines:
            return Unknown("", lines)

        if self.debug:
            self.logger.debug(f"Reading block start with: {lines[0]}")

        try:
            # Filter out comment lines (starting with '$')
            filtered_lines = [
                line for line in lines if not line.strip().startswith("$")]

            if not filtered_lines:
                # The block may have only contained comments
                return Unknown("", lines)

            keyword_line = filtered_lines[0].upper()
            keyword_class, _ = self._parse_keyword_name(keyword_line)

            if keyword_class:
                return keyword_class(keyword_line, filtered_lines)
            else:
                #return Unknown(keyword_line, filtered_lines[1:])
                return Unknown(keyword_line, lines[1:])
        except Exception as e:
            return self._unparsed_block(lines, e)

    def _unparsed_block(self, lines: List[str], error: Exception) -> LSDynaKeyword:
        """Keep a block whose parsing failed, verbatim, as ``Unknown``.

        The block is logged and passed through unchanged, so writing the file
        back reproduces it rather than dropping it.
        """
        keyword_line = lines[0].strip().upper()
        self.logger.error(f"Error {error} reading: \"{lines[0].strip()}\" "
                          f"-- block kept verbatim as Unknown")
        return Unknown(keyword_line, lines[1:])

    def _create_keyword_generator(self):
        """Creates a generator that yields keywords from the file."""
        def gen() -> Iterator[LSDynaKeyword]:
            line_iterator = self._line_iterator(
                self.filename, self.follow_include)
            current_keyword_lines = []
            for line in line_iterator:
                if line.startswith('*') and not line.startswith('$'):
                    if current_keyword_lines:
                        yield self._parse_keyword_block(current_keyword_lines)
                    current_keyword_lines = [line]
                else:
                    if current_keyword_lines:
                        current_keyword_lines.append(line)
            if current_keyword_lines:
                yield self._parse_keyword_block(current_keyword_lines)
            self._fully_parsed = True

        self._keyword_generator = gen()

    def _create_keyword_generator_readlisted(self, keyword_type_list: List[KeywordType]):
        """Creates a generator that yields keywords from the file, parsing only listed types."""
        def gen() -> Iterator[LSDynaKeyword]:
            line_iterator = self._line_iterator(
                self.filename, self.follow_include)
            current_keyword_lines = []

            def _parse_block_if_listed(lines: List[str]) -> LSDynaKeyword:
                if not lines:
                    return Unknown("", lines)

                try:
                    # Filter out comment lines (starting with '$')
                    filtered_lines = [
                        line for line in lines if not line.strip().startswith("$")]

                    if not filtered_lines:
                        # The block may have only contained comments
                        return Unknown("", lines)

                    keyword_line = filtered_lines[0].upper()
                    keyword_class, _ = self._parse_keyword_name(keyword_line,warn=False)
                    
                    # Determine type from the keyword string
                    kw_type, _ = LSDynaKeyword._parse_keyword_name(keyword_line)

                    if keyword_class and kw_type in keyword_type_list:
                        return keyword_class(keyword_line, filtered_lines)
                    # Not parsed now.  The placeholder writes back verbatim,
                    # and keeps its lines so that keywords() and
                    # find_keywords() can parse it properly when asked.
                    placeholder = Unknown(keyword_line, lines[1:])
                    placeholder._deferred_lines = lines
                    return placeholder
                except Exception as e:
                    return self._unparsed_block(lines, e)

            for line in line_iterator:
                if line.startswith('*') and not line.startswith('$'):
                    if current_keyword_lines:
                        yield _parse_block_if_listed(current_keyword_lines)
                    current_keyword_lines = [line]
                else:
                    if current_keyword_lines:
                        current_keyword_lines.append(line)
            if current_keyword_lines:
                yield _parse_block_if_listed(current_keyword_lines)
            self._fully_parsed = True

        self._keyword_generator = gen()

    def _read_all(self, follow_include: any = None):
        """Read all keywords from the file"""
        if self._fully_parsed:
            return

        if follow_include is not None and follow_include != self.follow_include:
            self._keywords.clear()
            self._include_files.clear()
            self.follow_include = follow_include
            self._keyword_generator = None
            self._fully_parsed = False

        if self._keyword_generator is None:
            self._create_keyword_generator()

        for keyword in self._keyword_generator:
            self._keywords.append(keyword)

    def _line_iterator(self, filepath: str, follow_include: bool) -> Iterator[str]:
        """A generator that yields lines from a file, following *INCLUDE directives."""
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                for line in f:
                    rstripped_line = line.rstrip()
                    if follow_include and rstripped_line.strip().upper().startswith('*INCLUDE'):
                        include_file = self._extract_include_filename(
                            rstripped_line)
                        if include_file:
                            base_dir = os.path.dirname(filepath)
                            full_path = os.path.join(base_dir, include_file)
                            if os.path.exists(full_path):
                                self._include_files.append(full_path)
                                yield from self._line_iterator(full_path, follow_include)
                            else:
                                self.logger.warning(
                                    f"Include file not found: {full_path}")
                    else:
                        yield rstripped_line
        except FileNotFoundError:
            self.logger.error(f"File not found: {filepath}")
        except Exception as e:
            self.logger.error(f"Error reading file {filepath}: {e}")

    def _extract_include_filename(self, line: str) -> Optional[str]:
        """Extract filename from *INCLUDE line"""
        # Simple regex to extract filename
        match = re.search(r'["\\](["\\][^"\\]+)["\\]', line)
        if match:
            return match.group(1)

        # Try without quotes
        parts = line.split()
        if len(parts) > 1:
            return parts[1]

        return None

    def _resolved(self, i: int) -> LSDynaKeyword:
        """Return cached keyword *i*, parsing it first if it was deferred.

        ``parameters()`` and ``set_parameters()`` parse only the *PARAMETER
        blocks and cache every other block as a placeholder.  This is where a
        placeholder becomes the keyword it really is.
        """
        kw = self._keywords[i]
        lines = getattr(kw, "_deferred_lines", None)
        if lines is not None:
            kw = self._parse_keyword_block(lines)
            self._keywords[i] = kw
        return kw

    def _ensure_generator(self, selective: Optional[List[KeywordType]] = None):
        """Start reading the file, unless a read is already under way.

        With *selective*, only those keyword types are parsed now.  An existing
        generator or cache is never replaced: doing so would restart the file
        and append every keyword a second time.
        """
        if self._keyword_generator is not None or self._fully_parsed:
            return
        if selective is not None and not self._keywords:
            self._create_keyword_generator_readlisted(selective)
        else:
            self._create_keyword_generator()

    def keywords(self) -> Iterator[LSDynaKeyword]:
        """Iterator over keywords, reading from the file as needed."""
        return self._iter_keywords(resolve=True)

    def _iter_keywords(self, resolve: bool = True,
                       selective: Optional[List[KeywordType]] = None
                       ) -> Iterator[LSDynaKeyword]:
        """Iterate over the cache, then the file.  With *resolve* False,
        deferred placeholders are yielded as they are, unparsed."""
        def iterator_gen():
            i = 0
            while True:
                if i < len(self._keywords):
                    yield self._resolved(i) if resolve else self._keywords[i]
                    i += 1
                elif not self._fully_parsed:
                    self._ensure_generator(selective)
                    try:
                        next_keyword = next(self._keyword_generator)
                        self._keywords.append(next_keyword)
                    except StopIteration:
                        break
                else:
                    break
        return iterator_gen()

    def write(self, filename: str):
        """Write all keywords to a file"""
        if not self._fully_parsed:
            self._read_all()
        with open(filename, 'w', encoding='utf-8') as f:
            for keyword in self._keywords:
                if self.debug:
                    self.logger.debug(f"Writing block: {keyword.type}")
                try:
                    keyword.write(f)
                except Exception as e:
                    self.logger.error(f"Error {e} writing:\n{keyword.type}")

    def find_keywords(self, keyword_type: KeywordType) -> List[LSDynaKeyword]:
        """Find all keywords of a specific type"""
        if not self._fully_parsed:
            self._read_all()
        return [kw for kw in (self._resolved(i) for i in range(len(self._keywords)))
                if kw.type == keyword_type]
        
    def _substitute_parameters_in_card(self, card: Dict[str, Any], updates_normalized: Dict[str, Any], key_pairs: List[Tuple[str, str]], context_name: str = "PARAMETER"):
        """
        Substitutes values in a card based on parameter names.

        Args:
            card (dict): The card dictionary (column name -> data array).
            updates_normalized (dict): Mapping of lowercase parameter name to new value.
            key_pairs (list): List of tuples (parameter_column_name, value_column_name).
            context_name (str): Name for logging purposes.
        """
        if not card:
            return

        # Use the first parameter column to determine number of rows
        # We assume standard LS-DYNA card structure where columns are aligned
        # However, we must ensure at least one key pair is provided and exists to check length
        if not key_pairs:
            return

        # Try to find a valid key to determine rows. 
        # Usually the first PRMR column is a good candidate.
        first_prmr_key = key_pairs[0][0]
        if first_prmr_key not in card:
            return

        num_rows = len(card[first_prmr_key])

        for r in range(num_rows):
            for prmr_key, val_key in key_pairs:
                # Ensure columns exist in the card data
                if prmr_key in card and val_key in card:
                    p_name = card[prmr_key][r]
                    
                    if p_name:
                        p_name_str = str(p_name).strip()
                        p_name_lower = p_name_str.lower()
                        
                        # Parameter names in the card include a type prefix (e.g. "RTERM")
                        # We match against the name without the prefix (e.g. "term")
                        p_name_match = p_name_lower[1:].strip() if len(p_name_lower) > 1 else ""

                        if p_name_match in updates_normalized:
                            new_val = updates_normalized[p_name_match]
                            old_val = card[val_key][r]
                            card[val_key][r] = new_val
                            self.logger.info(f"[{context_name}] Updated {p_name_str}: {old_val} -> {new_val}")

    _PARAMETER_TYPES = [KeywordType.PARAMETER, KeywordType.PARAMETER_EXPRESSION]

    def parameters(self) -> Dict[str, Union[float, int, str]]:
        """
        Returns a dictionary of parameter names and values found in the file.
        """
        params = {}

        # Parse only the *PARAMETER blocks if nothing has been read yet.  The
        # rest are cached as placeholders that keywords() parses on demand.
        for kw in self._iter_keywords(resolve=False,
                                      selective=self._PARAMETER_TYPES):
             # --- Handle *PARAMETER ---
            if kw.type == KeywordType.PARAMETER:
                card1 = kw.cards.get('Card 1')
                if card1:
                    # *PARAMETER has up to 4 pairs per row: PRMR1, VAL1, ..., PRMR4, VAL4
                    for i in range(1, 5):
                        p_col = f"PRMR{i}"
                        v_col = f"VAL{i}"
                        if p_col in card1 and v_col in card1:
                            names = card1[p_col]
                            vals = card1[v_col]
                            for name, val in zip(names, vals):
                                if name: # Check if name is not empty/None
                                    name_str = str(name).strip()
                                    if len(name_str) > 1:
                                        params[name_str[1:].strip()] = val
                                    elif len(name_str) == 1:
                                        # Should not happen for valid parameters, but handle just in case
                                        params[""] = val

            # --- Handle *PARAMETER_EXPRESSION ---
            elif kw.type == KeywordType.PARAMETER_EXPRESSION:
                card1 = kw.cards.get('Card 1')
                if card1:
                    if "PRMR1" in card1 and "EXPRESSION1" in card1:
                         names = card1["PRMR1"]
                         vals = card1["EXPRESSION1"]
                         for name, val in zip(names, vals):
                             if name:
                                 name_str = str(name).strip()
                                 if len(name_str) > 1:
                                     params[name_str[1:].strip()] = val
                                 elif len(name_str) == 1:
                                     params[""] = val
        return params

    def set_parameters(self, params_update_dict: Dict[str, Union[str, float, int]]):
        """
        Updates parameters in the file based on the dictionary.
        
        Args:
            params_update_dict (dict): Dictionary where keys are parameter names (str)
                                    and values are the new values (float, int, str).
                                    Keys are matched case-insensitively.
        """
        # Normalize dictionary keys to lower case for case-insensitive matching
        updates_normalized = {k.lower(): v for k, v in params_update_dict.items()}

        # Parse only the *PARAMETER blocks if nothing has been read yet; see
        # parameters().  The edited keywords stay in the cache for write().
        for kw in self._iter_keywords(resolve=False,
                                      selective=self._PARAMETER_TYPES):
            
            # --- Handle *PARAMETER ---
            if kw.type == KeywordType.PARAMETER:
                self.logger.debug(f"Found *PARAMETER keyword at line {kw._start_line if hasattr(kw, '_start_line') else 'unknown'}")
                
                card1 = kw.cards.get('Card 1')
                # *PARAMETER has up to 4 pairs per row: PRMR1, VAL1, ..., PRMR4, VAL4
                key_pairs = [(f"PRMR{i}", f"VAL{i}") for i in range(1, 5)]
                self._substitute_parameters_in_card(card1, updates_normalized, key_pairs, "PARAMETER")

            # --- Handle *PARAMETER_EXPRESSION ---
            elif kw.type == KeywordType.PARAMETER_EXPRESSION:
                self.logger.debug(f"Found *PARAMETER_EXPRESSION keyword")
                
                card1 = kw.cards.get('Card 1')
                # *PARAMETER_EXPRESSION has PRMR1 and EXPRESSION1
                key_pairs = [("PRMR1", "EXPRESSION1")]
                self._substitute_parameters_in_card(card1, updates_normalized, key_pairs, "PARAMETER_EXPRESSION")
