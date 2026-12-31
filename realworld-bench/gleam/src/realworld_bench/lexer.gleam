import gleam/bit_array
import gleam/list
import gleam/result

pub type Token {
  Number(Int)
  Name(String)
  KeywordLet
  KeywordIn
  KeywordIf
  KeywordThen
  KeywordElse
  Plus
  Minus
  Star
  Slash
  Equals
  LeftParen
  RightParen
}

pub type SyntaxError {
  InvalidInput(rest: BitArray)
  UnexpectedToken(Token)
  UnexpectedEnd
}

pub fn lex(source: String) -> Result(List(Token), SyntaxError) {
  source
  |> bit_array.from_string
  |> lex_loop([])
  |> result.map(list.reverse)
}

/// The tokens are collected in reverse.
fn lex_loop(
  source: BitArray,
  tokens: List(Token),
) -> Result(List(Token), SyntaxError) {
  case source {
    <<>> -> Ok(tokens)
    <<" ", rest:bytes>> | <<"\t", rest:bytes>> | <<"\r", rest:bytes>> ->
      lex_loop(rest, tokens)
    <<"+", rest:bytes>> -> lex_loop(rest, [Plus, ..tokens])
    <<"-", rest:bytes>> -> lex_loop(rest, [Minus, ..tokens])
    <<"*", rest:bytes>> -> lex_loop(rest, [Star, ..tokens])
    <<"/", rest:bytes>> -> lex_loop(rest, [Slash, ..tokens])
    <<"=", rest:bytes>> -> lex_loop(rest, [Equals, ..tokens])
    <<"(", rest:bytes>> -> lex_loop(rest, [LeftParen, ..tokens])
    <<")", rest:bytes>> -> lex_loop(rest, [RightParen, ..tokens])
    <<c, _:bytes>> if c >= 0x30 && c <= 0x39 -> {
      let #(number, rest) = lex_number(source, 0)
      lex_loop(rest, [number, ..tokens])
    }
    <<c, _:bytes>>
      if c >= 0x61 && c <= 0x7a || c >= 0x41 && c <= 0x5a || c == 0x5f
    -> {
      let #(word, rest) = lex_word(source, <<>>)
      lex_loop(rest, [word, ..tokens])
    }
    _ -> Error(InvalidInput(source))
  }
}

fn lex_number(source: BitArray, value: Int) -> #(Token, BitArray) {
  case source {
    <<c, rest:bytes>> if c >= 0x30 && c <= 0x39 ->
      lex_number(rest, value * 10 + c - 0x30)
    _ -> #(Number(value), source)
  }
}

fn lex_word(source: BitArray, word: BitArray) -> #(Token, BitArray) {
  case source {
    <<c, rest:bytes>>
      if c >= 0x61
      && c <= 0x7a
      || c >= 0x41
      && c <= 0x5a
      || c >= 0x30
      && c <= 0x39
      || c == 0x5f
    -> lex_word(rest, <<word:bits, c>>)
    _ -> #(word_token(word), source)
  }
}

fn word_token(word: BitArray) -> Token {
  let assert Ok(word) = bit_array.to_string(word)
  case word {
    "let" -> KeywordLet
    "in" -> KeywordIn
    "if" -> KeywordIf
    "then" -> KeywordThen
    "else" -> KeywordElse
    _ -> Name(word)
  }
}
