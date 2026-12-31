use std::collections::HashMap;

use crate::Outcome;
use crate::checksum::{MASK, mix};

#[derive(Clone, Copy, PartialEq, Debug)]
enum Token<'a> {
    Int(i32),
    Ident(&'a str),
    Let,
    In,
    If,
    Then,
    Else,
    Symbol(char),
}

#[derive(Clone, Copy)]
enum BinOp {
    Add,
    Sub,
    Mul,
    Div,
}

enum Expr<'a> {
    Int(i32),
    Var(&'a str),
    Neg(Box<Expr<'a>>),
    Binary(BinOp, Box<Expr<'a>>, Box<Expr<'a>>),
    Let(&'a str, Box<Expr<'a>>, Box<Expr<'a>>),
    If(Box<Expr<'a>>, Box<Expr<'a>>, Box<Expr<'a>>),
}

fn tokenize(line: &str) -> Vec<Token<'_>> {
    let mut tokens = Vec::new();
    let mut rest = line.trim_start();
    while let Some(first) = rest.chars().next() {
        let len = if first.is_ascii_digit() {
            rest.find(|c: char| !c.is_ascii_digit()).unwrap_or(rest.len())
        } else if first.is_ascii_alphabetic() {
            rest.find(|c: char| !c.is_ascii_alphanumeric()).unwrap_or(rest.len())
        } else {
            first.len_utf8()
        };
        let (text, tail) = rest.split_at(len);
        tokens.push(match text {
            "let" => Token::Let,
            "in" => Token::In,
            "if" => Token::If,
            "then" => Token::Then,
            "else" => Token::Else,
            _ if first.is_ascii_digit() => Token::Int(text.parse().expect("integer out of range")),
            _ if first.is_ascii_alphabetic() => Token::Ident(text),
            _ => Token::Symbol(first),
        });
        rest = tail.trim_start();
    }
    tokens
}

struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    pos: usize,
}

impl<'a> Parser<'a> {
    fn parse(line: &'a str) -> Expr<'a> {
        let mut parser = Parser { tokens: tokenize(line), pos: 0 };
        let expr = parser.expr();
        assert_eq!(parser.peek(), None, "trailing tokens");
        expr
    }

    fn peek(&self) -> Option<Token<'a>> {
        self.tokens.get(self.pos).copied()
    }

    fn next(&mut self) -> Token<'a> {
        let token = self.peek().expect("unexpected end of input");
        self.pos += 1;
        token
    }

    fn expect(&mut self, expected: Token<'a>) {
        assert_eq!(self.next(), expected);
    }

    fn expr(&mut self) -> Expr<'a> {
        match self.peek() {
            Some(Token::Let) => {
                self.next();
                let Token::Ident(name) = self.next() else {
                    panic!("expected an identifier after `let`");
                };
                self.expect(Token::Symbol('='));
                let value = self.expr();
                self.expect(Token::In);
                let body = self.expr();
                Expr::Let(name, Box::new(value), Box::new(body))
            }
            Some(Token::If) => {
                self.next();
                let cond = self.expr();
                self.expect(Token::Then);
                let then = self.expr();
                self.expect(Token::Else);
                let otherwise = self.expr();
                Expr::If(Box::new(cond), Box::new(then), Box::new(otherwise))
            }
            _ => self.add(),
        }
    }

    fn add(&mut self) -> Expr<'a> {
        let mut lhs = self.mul();
        loop {
            let op = match self.peek() {
                Some(Token::Symbol('+')) => BinOp::Add,
                Some(Token::Symbol('-')) => BinOp::Sub,
                _ => return lhs,
            };
            self.next();
            lhs = Expr::Binary(op, Box::new(lhs), Box::new(self.mul()));
        }
    }

    fn mul(&mut self) -> Expr<'a> {
        let mut lhs = self.atom();
        loop {
            let op = match self.peek() {
                Some(Token::Symbol('*')) => BinOp::Mul,
                Some(Token::Symbol('/')) => BinOp::Div,
                _ => return lhs,
            };
            self.next();
            lhs = Expr::Binary(op, Box::new(lhs), Box::new(self.atom()));
        }
    }

    fn atom(&mut self) -> Expr<'a> {
        if matches!(self.peek(), Some(Token::Let | Token::If)) {
            return self.expr();
        }
        match self.next() {
            Token::Int(n) => Expr::Int(n),
            Token::Ident(name) => Expr::Var(name),
            Token::Symbol('-') => Expr::Neg(Box::new(self.atom())),
            Token::Symbol('(') => {
                let inner = self.expr();
                self.expect(Token::Symbol(')'));
                inner
            }
            token => panic!("unexpected token: {token:?}"),
        }
    }
}

impl BinOp {
    fn apply(self, a: i32, b: i32) -> i32 {
        match self {
            BinOp::Add => a + b,
            BinOp::Sub => a - b,
            BinOp::Mul => a * b,
            BinOp::Div if b == 0 => 0,
            BinOp::Div => a / b,
        }
    }
}

impl<'a> Expr<'a> {
    fn fold(self) -> Expr<'a> {
        match self {
            Expr::Int(_) | Expr::Var(_) => self,
            Expr::Neg(inner) => match inner.fold() {
                Expr::Int(n) => Expr::Int(-n),
                inner => Expr::Neg(Box::new(inner)),
            },
            Expr::Binary(op, lhs, rhs) => match (op, lhs.fold(), rhs.fold()) {
                (_, Expr::Int(a), Expr::Int(b)) => Expr::Int(op.apply(a, b)),
                (BinOp::Add, e, Expr::Int(0)) | (BinOp::Add, Expr::Int(0), e) => e,
                (BinOp::Mul, e, Expr::Int(1)) | (BinOp::Mul, Expr::Int(1), e) => e,
                (BinOp::Mul, _, Expr::Int(0)) | (BinOp::Mul, Expr::Int(0), _) => Expr::Int(0),
                (_, lhs, rhs) => Expr::Binary(op, Box::new(lhs), Box::new(rhs)),
            },
            Expr::Let(name, value, body) => {
                Expr::Let(name, Box::new(value.fold()), Box::new(body.fold()))
            }
            Expr::If(cond, then, otherwise) => match cond.fold() {
                Expr::Int(0) => otherwise.fold(),
                Expr::Int(_) => then.fold(),
                cond => Expr::If(
                    Box::new(cond),
                    Box::new(then.fold()),
                    Box::new(otherwise.fold()),
                ),
            },
        }
    }

    fn count(&self) -> i32 {
        match self {
            Expr::Int(_) | Expr::Var(_) => 1,
            Expr::Neg(inner) => 1 + inner.count(),
            Expr::Binary(_, a, b) | Expr::Let(_, a, b) => 1 + a.count() + b.count(),
            Expr::If(cond, then, otherwise) => {
                1 + cond.count() + then.count() + otherwise.count()
            }
        }
    }

    fn eval(&self, env: &mut HashMap<&'a str, i32>) -> i32 {
        match self {
            Expr::Int(n) => *n,
            Expr::Var(name) => env.get(name).copied().unwrap_or(0),
            Expr::Neg(inner) => -inner.eval(env),
            Expr::Binary(op, lhs, rhs) => op.apply(lhs.eval(env), rhs.eval(env)),
            Expr::Let(name, value, body) => {
                let value = value.eval(env);
                let shadowed = env.insert(name, value);
                let result = body.eval(env);
                match shadowed {
                    Some(previous) => env.insert(name, previous),
                    None => env.remove(name),
                };
                result
            }
            Expr::If(cond, then, otherwise) => {
                if cond.eval(env) != 0 { then.eval(env) } else { otherwise.eval(env) }
            }
        }
    }
}

pub fn run(input: &str) -> Outcome {
    let mut env = HashMap::from([("x", 7), ("y", 13), ("z", 5)]);
    let (mut exprs, mut nodes, mut total, mut ck) = (0, 0, 0, 0);
    for line in input.lines().filter(|line| !line.is_empty()) {
        let expr = Parser::parse(line).fold();
        let value = expr.eval(&mut env);
        exprs += 1;
        nodes += expr.count();
        total = (total + value.abs()) & MASK;
        ck = mix(ck, value & 0xff);
    }
    Outcome {
        summary: format!("ast_eval exprs={exprs} nodes={nodes} val={total} ck={ck}"),
        checksum: ck,
    }
}
