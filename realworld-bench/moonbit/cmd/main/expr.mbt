///|
enum Operator {
  Add
  Sub
  Mul
  Div
}

///|
enum Expr {
  IntLit(Int32)
  Var(String)
  Neg(Expr)
  Binary(Operator, Expr, Expr)
  Let(name~ : String, value~ : Expr, body~ : Expr)
  If(cond~ : Expr, then~ : Expr, otherwise~ : Expr)
}

///|
struct Parser {
  tokens : Array[Token]
  mut pos : Int32
}

///|
fn Parser::peek(self : Parser) -> Token? {
  self.tokens.get(self.pos)
}

///|
fn Parser::advance(self : Parser) -> Token raise {
  guard self.peek() is Some(token) else {
    fail("unexpected end of the expression")
  }
  self.pos += 1
  token
}

///|
fn Parser::expect(self : Parser, expected : Token) -> Unit raise {
  guard self.advance() == expected else {
    fail("unexpected token before position \{self.pos}")
  }
}

///|
fn Parser::expr(self : Parser) -> Expr raise {
  match self.peek() {
    Some(Let) => {
      self.pos += 1
      guard self.advance() is Name(name) else {
        fail("expected a name after `let`")
      }
      self.expect(Symbol('='))
      let value = self.expr()
      self.expect(In)
      Let(name~, value~, body=self.expr())
    }
    Some(If) => {
      self.pos += 1
      let cond = self.expr()
      self.expect(Then)
      let then = self.expr()
      self.expect(Else)
      If(cond~, then~, otherwise=self.expr())
    }
    _ => self.sum()
  }
}

///|
fn Parser::sum(self : Parser) -> Expr raise {
  let mut left = self.product()
  while self.peek() is Some(Symbol('+' | '-' as symbol)) {
    self.pos += 1
    let op : Operator = if symbol == '+' { Add } else { Sub }
    left = Binary(op, left, self.product())
  }
  left
}

///|
fn Parser::product(self : Parser) -> Expr raise {
  let mut left = self.atom()
  while self.peek() is Some(Symbol('*' | '/' as symbol)) {
    self.pos += 1
    let op : Operator = if symbol == '*' { Mul } else { Div }
    left = Binary(op, left, self.atom())
  }
  left
}

///|
fn Parser::atom(self : Parser) -> Expr raise {
  // `let` and `if` can also be operands without parentheses.
  if self.peek() is Some(Let | If) {
    return self.expr()
  }
  match self.advance() {
    Number(n) => IntLit(n)
    Name(name) => Var(name)
    Symbol('-') => Neg(self.atom())
    Symbol('(') => {
      let inner = self.expr()
      self.expect(Symbol(')'))
      inner
    }
    _ => fail("unexpected token before position \{self.pos}")
  }
}

///|
fn Expr::parse(source : StringView) -> Expr raise {
  let parser = Parser::{ tokens: tokenize(source), pos: 0, }
  let expr = parser.expr()
  guard parser.peek() is None else {
    fail("unexpected token after the expression")
  }
  expr
}

///|
/// `/` truncates toward zero. Division by zero gives 0.
fn Operator::apply(self : Operator, a : Int32, b : Int32) -> Int32 {
  match self {
    Add => a + b
    Sub => a - b
    Mul => a * b
    Div => if b == 0 { 0 } else { a / b }
  }
}

///|
fn Expr::fold(self : Expr) -> Expr {
  match self {
    IntLit(_) | Var(_) => self
    Neg(operand) =>
      match operand.fold() {
        IntLit(n) => IntLit(-n)
        folded => Neg(folded)
      }
    Binary(op, left, right) =>
      match (op, left.fold(), right.fold()) {
        (_, IntLit(a), IntLit(b)) => IntLit(op.apply(a, b))
        (Add, x, IntLit(0)) | (Add, IntLit(0), x) => x
        (Mul, _, IntLit(0)) | (Mul, IntLit(0), _) => IntLit(0)
        (Mul, x, IntLit(1)) | (Mul, IntLit(1), x) => x
        (_, left, right) => Binary(op, left, right)
      }
    Let(name~, value~, body~) =>
      Let(name~, value=value.fold(), body=body.fold())
    If(cond~, then~, otherwise~) =>
      match cond.fold() {
        IntLit(0) => otherwise.fold()
        IntLit(_) => then.fold()
        cond => If(cond~, then=then.fold(), otherwise=otherwise.fold())
      }
  }
}

///|
fn Expr::count_nodes(self : Expr) -> Int32 {
  match self {
    IntLit(_) | Var(_) => 1
    Neg(operand) => 1 + operand.count_nodes()
    Binary(_, a, b) | Let(value=a, body=b, ..) =>
      1 + a.count_nodes() + b.count_nodes()
    If(cond~, then~, otherwise~) =>
      1 + cond.count_nodes() + then.count_nodes() + otherwise.count_nodes()
  }
}

///|
/// The value of the expression. A variable that is not in `env` is 0.
fn Expr::eval(self : Expr, env : @hashmap.HashMap[String, Int32]) -> Int32 {
  match self {
    IntLit(n) => n
    Var(name) => env.get(name).unwrap_or(0)
    Neg(operand) => -operand.eval(env)
    Binary(op, left, right) => op.apply(left.eval(env), right.eval(env))
    Let(name~, value~, body~) => body.eval(env.insert(name, value.eval(env)))
    If(cond~, then~, otherwise~) =>
      if cond.eval(env) != 0 {
        then.eval(env)
      } else {
        otherwise.eval(env)
      }
  }
}
