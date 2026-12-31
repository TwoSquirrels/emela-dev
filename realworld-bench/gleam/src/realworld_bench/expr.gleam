//// The expression language: parsing, constant folding and evaluation.

import gleam/dict.{type Dict}
import gleam/result
import realworld_bench/lexer.{type SyntaxError, type Token}

pub type Operator {
  Add
  Subtract
  Multiply
  Divide
}

pub type Expr {
  IntLit(Int)
  Var(String)
  Negate(Expr)
  Binary(op: Operator, left: Expr, right: Expr)
  Let(name: String, value: Expr, body: Expr)
  If(condition: Expr, then: Expr, otherwise: Expr)
}

/// What was read, and the tokens after it.
type Parsed =
  Result(#(Expr, List(Token)), SyntaxError)

pub fn parse(source: String) -> Result(Expr, SyntaxError) {
  use tokens <- result.try(lexer.lex(source))
  use #(expr, rest) <- result.try(parse_expr(tokens))
  case rest {
    [] -> Ok(expr)
    [token, ..] -> Error(lexer.UnexpectedToken(token))
  }
}

fn parse_expr(tokens: List(Token)) -> Parsed {
  case tokens {
    [lexer.KeywordLet, lexer.Name(name), lexer.Equals, ..rest] -> {
      use #(value, rest) <- result.try(parse_expr(rest))
      use rest <- result.try(expect(lexer.KeywordIn, rest))
      use #(body, rest) <- result.map(parse_expr(rest))
      #(Let(name:, value:, body:), rest)
    }
    [lexer.KeywordIf, ..rest] -> {
      use #(condition, rest) <- result.try(parse_expr(rest))
      use rest <- result.try(expect(lexer.KeywordThen, rest))
      use #(then, rest) <- result.try(parse_expr(rest))
      use rest <- result.try(expect(lexer.KeywordElse, rest))
      use #(otherwise, rest) <- result.map(parse_expr(rest))
      #(If(condition:, then:, otherwise:), rest)
    }
    _ -> {
      use #(first, rest) <- result.try(parse_product(tokens))
      parse_sum(first, rest)
    }
  }
}

fn parse_sum(left: Expr, tokens: List(Token)) -> Parsed {
  case tokens {
    [lexer.Plus, ..rest] -> {
      use #(right, rest) <- result.try(parse_product(rest))
      parse_sum(Binary(Add, left, right), rest)
    }
    [lexer.Minus, ..rest] -> {
      use #(right, rest) <- result.try(parse_product(rest))
      parse_sum(Binary(Subtract, left, right), rest)
    }
    _ -> Ok(#(left, tokens))
  }
}

fn parse_product(tokens: List(Token)) -> Parsed {
  use #(first, rest) <- result.try(parse_atom(tokens))
  parse_factors(first, rest)
}

fn parse_factors(left: Expr, tokens: List(Token)) -> Parsed {
  case tokens {
    [lexer.Star, ..rest] -> {
      use #(right, rest) <- result.try(parse_atom(rest))
      parse_factors(Binary(Multiply, left, right), rest)
    }
    [lexer.Slash, ..rest] -> {
      use #(right, rest) <- result.try(parse_atom(rest))
      parse_factors(Binary(Divide, left, right), rest)
    }
    _ -> Ok(#(left, tokens))
  }
}

fn parse_atom(tokens: List(Token)) -> Parsed {
  case tokens {
    [lexer.Number(n), ..rest] -> Ok(#(IntLit(n), rest))
    [lexer.Name(name), ..rest] -> Ok(#(Var(name), rest))
    [lexer.Minus, ..rest] -> {
      use #(operand, rest) <- result.map(parse_atom(rest))
      #(Negate(operand), rest)
    }
    [lexer.LeftParen, ..rest] -> {
      use #(inner, rest) <- result.try(parse_expr(rest))
      use rest <- result.map(expect(lexer.RightParen, rest))
      #(inner, rest)
    }
    // The inputs also have `let` and `if` as operands without parentheses.
    [lexer.KeywordLet, ..] | [lexer.KeywordIf, ..] -> parse_expr(tokens)
    [token, ..] -> Error(lexer.UnexpectedToken(token))
    [] -> Error(lexer.UnexpectedEnd)
  }
}

fn expect(
  expected: Token,
  tokens: List(Token),
) -> Result(List(Token), SyntaxError) {
  case tokens {
    [token, ..rest] if token == expected -> Ok(rest)
    [token, ..] -> Error(lexer.UnexpectedToken(token))
    [] -> Error(lexer.UnexpectedEnd)
  }
}

pub fn fold(expr: Expr) -> Expr {
  case expr {
    IntLit(_) | Var(_) -> expr
    Negate(operand) ->
      case fold(operand) {
        IntLit(n) -> IntLit(-n)
        folded -> Negate(folded)
      }
    Binary(op, left, right) -> fold_binary(op, fold(left), fold(right))
    Let(name:, value:, body:) ->
      Let(name:, value: fold(value), body: fold(body))
    If(condition:, then:, otherwise:) ->
      case fold(condition) {
        IntLit(0) -> fold(otherwise)
        IntLit(_) -> fold(then)
        folded -> If(folded, fold(then), fold(otherwise))
      }
  }
}

fn fold_binary(op: Operator, left: Expr, right: Expr) -> Expr {
  case op, left, right {
    _, IntLit(a), IntLit(b) -> IntLit(apply(op, a, b))
    Add, x, IntLit(0) | Add, IntLit(0), x -> x
    Multiply, _, IntLit(0) | Multiply, IntLit(0), _ -> IntLit(0)
    Multiply, x, IntLit(1) | Multiply, IntLit(1), x -> x
    _, _, _ -> Binary(op, left, right)
  }
}

/// Division truncates toward zero, and division by zero gives 0. Both are how
/// `/` works in Gleam.
fn apply(op: Operator, a: Int, b: Int) -> Int {
  case op {
    Add -> a + b
    Subtract -> a - b
    Multiply -> a * b
    Divide -> a / b
  }
}

pub fn count_nodes(expr: Expr) -> Int {
  case expr {
    IntLit(_) | Var(_) -> 1
    Negate(operand) -> 1 + count_nodes(operand)
    Binary(_, a, b) | Let(_, a, b) -> 1 + count_nodes(a) + count_nodes(b)
    If(condition:, then:, otherwise:) ->
      1 + count_nodes(condition) + count_nodes(then) + count_nodes(otherwise)
  }
}

/// The value of `expr`. A variable that is not in `env` is 0.
pub fn eval(expr: Expr, env: Dict(String, Int)) -> Int {
  case expr {
    IntLit(n) -> n
    Var(name) -> dict.get(env, name) |> result.unwrap(0)
    Negate(operand) -> -eval(operand, env)
    Binary(op, left, right) -> apply(op, eval(left, env), eval(right, env))
    Let(name:, value:, body:) ->
      eval(body, dict.insert(env, name, eval(value, env)))
    If(condition:, then:, otherwise:) ->
      case eval(condition, env) {
        0 -> eval(otherwise, env)
        _ -> eval(then, env)
      }
  }
}
