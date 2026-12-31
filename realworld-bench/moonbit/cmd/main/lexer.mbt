///|
#derive(Eq, Debug)
enum Token {
  Number(Int32)
  Name(String)
  Let
  In
  If
  Then
  Else
  Symbol(Char)
}

///|
fn tokenize(source : StringView) -> Array[Token] raise {
  let tokens = []
  for rest = source {
    lexmatch rest {
      re"^$" => return tokens
      (re"^[ \t\r]+", after=rest) => continue rest
      (re"^[0-9]+" as digits, after=rest) => {
        tokens.push(Number(@string.parse_int(digits, radix=10)))
        continue rest
      }
      (re"^[A-Za-z_][A-Za-z0-9_]*" as word, after=rest) => {
        tokens.push(
          match word {
            "let" => Let
            "in" => In
            "if" => If
            "then" => Then
            "else" => Else
            _ => Name(word.to_owned())
          },
        )
        continue rest
      }
      (re"^[\-+*/=()]" as symbol, after=rest) => {
        tokens.push(Symbol(symbol))
        continue rest
      }
      _ => fail("unexpected input: \{rest}")
    }
  }
}
