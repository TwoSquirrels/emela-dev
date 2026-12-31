package main

import (
	"fmt"
	"strconv"
	"strings"
)

type expr interface{ isExpr() }

type (
	intLit     struct{ value int32 }
	varRef     struct{ name string }
	negate     struct{ operand expr }
	binaryExpr struct {
		op       byte
		lhs, rhs expr
	}
	letIn struct {
		name        string
		value, body expr
	}
	ifElse struct{ cond, then, otherwise expr }
)

func (*intLit) isExpr()     {}
func (*varRef) isExpr()     {}
func (*negate) isExpr()     {}
func (*binaryExpr) isExpr() {}
func (*letIn) isExpr()      {}
func (*ifElse) isExpr()     {}

func isDigit(c byte) bool  { return '0' <= c && c <= '9' }
func isLetter(c byte) bool { return 'a' <= c && c <= 'z' || 'A' <= c && c <= 'Z' }

func tokenize(line string) []string {
	var tokens []string
	for i := 0; i < len(line); {
		c := line[i]
		if c == ' ' || c == '\t' {
			i++
			continue
		}
		start := i
		i++
		if isDigit(c) {
			for i < len(line) && isDigit(line[i]) {
				i++
			}
		} else if isLetter(c) {
			for i < len(line) && (isLetter(line[i]) || isDigit(line[i])) {
				i++
			}
		}
		tokens = append(tokens, line[start:i])
	}
	return tokens
}

type parser struct {
	tokens []string
	pos    int
	err    error
}

func parseExpr(line string) (expr, error) {
	p := &parser{tokens: tokenize(line)}
	e := p.expr()
	if p.err == nil && p.pos != len(p.tokens) {
		p.fail("trailing token %q", p.peek())
	}
	return e, p.err
}

// fail records the first error and skips to the end so that parsing unwinds.
func (p *parser) fail(format string, args ...any) {
	if p.err == nil {
		p.err = fmt.Errorf(format, args...)
	}
	p.pos = len(p.tokens)
}

// peek returns "" at the end of input.
func (p *parser) peek() string {
	if p.pos < len(p.tokens) {
		return p.tokens[p.pos]
	}
	return ""
}

func (p *parser) next() string {
	token := p.peek()
	if token == "" {
		p.fail("unexpected end of input")
		return ""
	}
	p.pos++
	return token
}

func (p *parser) expect(want string) {
	if got := p.next(); got != want {
		p.fail("expected %q, got %q", want, got)
	}
}

func (p *parser) expr() expr {
	switch p.peek() {
	case "let":
		p.next()
		name := p.next()
		p.expect("=")
		value := p.expr()
		p.expect("in")
		return &letIn{name: name, value: value, body: p.expr()}
	case "if":
		p.next()
		cond := p.expr()
		p.expect("then")
		then := p.expr()
		p.expect("else")
		return &ifElse{cond: cond, then: then, otherwise: p.expr()}
	default:
		return p.add()
	}
}

func (p *parser) add() expr {
	lhs := p.mul()
	for p.peek() == "+" || p.peek() == "-" {
		op := p.next()[0]
		lhs = &binaryExpr{op: op, lhs: lhs, rhs: p.mul()}
	}
	return lhs
}

func (p *parser) mul() expr {
	lhs := p.atom()
	for p.peek() == "*" || p.peek() == "/" {
		op := p.next()[0]
		lhs = &binaryExpr{op: op, lhs: lhs, rhs: p.atom()}
	}
	return lhs
}

func (p *parser) atom() expr {
	if token := p.peek(); token == "let" || token == "if" {
		return p.expr()
	}
	token := p.next()
	switch {
	case token == "-":
		return &negate{operand: p.atom()}
	case token == "(":
		inner := p.expr()
		p.expect(")")
		return inner
	case token != "" && isDigit(token[0]):
		n, err := strconv.ParseInt(token, 10, 32)
		if err != nil {
			p.fail("%w", err)
		}
		return &intLit{value: int32(n)}
	case token != "" && isLetter(token[0]):
		return &varRef{name: token}
	default:
		p.fail("unexpected token %q", token)
		return nil
	}
}

func applyOp(op byte, a, b int32) int32 {
	switch op {
	case '+':
		return a + b
	case '-':
		return a - b
	case '*':
		return a * b
	default:
		if b == 0 {
			return 0
		}
		return a / b
	}
}

func isInt(e expr, value int32) bool {
	lit, ok := e.(*intLit)
	return ok && lit.value == value
}

func foldBinary(op byte, lhs, rhs expr) expr {
	if a, ok := lhs.(*intLit); ok {
		if b, ok := rhs.(*intLit); ok {
			return &intLit{value: applyOp(op, a.value, b.value)}
		}
	}
	switch {
	case op == '+' && isInt(rhs, 0), op == '*' && isInt(rhs, 1):
		return lhs
	case op == '+' && isInt(lhs, 0), op == '*' && isInt(lhs, 1):
		return rhs
	case op == '*' && (isInt(lhs, 0) || isInt(rhs, 0)):
		return &intLit{value: 0}
	default:
		return &binaryExpr{op: op, lhs: lhs, rhs: rhs}
	}
}

func fold(e expr) expr {
	switch e := e.(type) {
	case *negate:
		operand := fold(e.operand)
		if lit, ok := operand.(*intLit); ok {
			return &intLit{value: -lit.value}
		}
		return &negate{operand: operand}
	case *binaryExpr:
		return foldBinary(e.op, fold(e.lhs), fold(e.rhs))
	case *letIn:
		return &letIn{name: e.name, value: fold(e.value), body: fold(e.body)}
	case *ifElse:
		cond := fold(e.cond)
		if lit, ok := cond.(*intLit); ok {
			if lit.value != 0 {
				return fold(e.then)
			}
			return fold(e.otherwise)
		}
		return &ifElse{cond: cond, then: fold(e.then), otherwise: fold(e.otherwise)}
	default:
		return e
	}
}

func countNodes(e expr) int {
	switch e := e.(type) {
	case *negate:
		return 1 + countNodes(e.operand)
	case *binaryExpr:
		return 1 + countNodes(e.lhs) + countNodes(e.rhs)
	case *letIn:
		return 1 + countNodes(e.value) + countNodes(e.body)
	case *ifElse:
		return 1 + countNodes(e.cond) + countNodes(e.then) + countNodes(e.otherwise)
	default:
		return 1
	}
}

func eval(e expr, env map[string]int32) int32 {
	switch e := e.(type) {
	case *intLit:
		return e.value
	case *varRef:
		return env[e.name]
	case *negate:
		return -eval(e.operand, env)
	case *binaryExpr:
		return applyOp(e.op, eval(e.lhs, env), eval(e.rhs, env))
	case *letIn:
		value := eval(e.value, env)
		previous, shadowed := env[e.name]
		env[e.name] = value
		result := eval(e.body, env)
		if shadowed {
			env[e.name] = previous
		} else {
			delete(env, e.name)
		}
		return result
	case *ifElse:
		if eval(e.cond, env) != 0 {
			return eval(e.then, env)
		}
		return eval(e.otherwise, env)
	default:
		panic(fmt.Sprintf("unknown expression %T", e))
	}
}

func runASTEval(input string) (outcome, error) {
	env := map[string]int32{"x": 7, "y": 13, "z": 5}
	exprs, nodes := 0, 0
	var total, ck int32
	for line := range strings.SplitSeq(input, "\n") {
		if line == "" {
			continue
		}
		parsed, err := parseExpr(line)
		if err != nil {
			return outcome{}, fmt.Errorf("%q: %w", line, err)
		}
		folded := fold(parsed)
		value := eval(folded, env)
		exprs++
		nodes += countNodes(folded)
		total = (total + max(value, -value)) & checksumMask
		ck = mix(ck, value&0xff)
	}
	return outcome{
		summary:  fmt.Sprintf("ast_eval exprs=%d nodes=%d val=%d ck=%d", exprs, nodes, total, ck),
		checksum: ck,
	}, nil
}
