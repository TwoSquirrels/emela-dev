import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.io.File
import java.nio.ByteBuffer
import java.util.Base64
import kotlin.math.abs
import kotlin.system.exitProcess

class Outcome(val summary: String, val checksum: Int)

// --- checksum ---

const val MASK = 0x3fffffff

fun mix(hash: Int, byte: Int): Int = ((hash and 0x01ffffff) * 31 + byte) and MASK

fun checksum(bytes: ByteArray, length: Int = bytes.size): Int {
    var hash = 0
    for (i in 0..<length) hash = mix(hash, bytes[i].toInt() and 0xff)
    return hash
}

// --- json_pipeline ---

class Order(val category: String, val amountCents: Int, val status: String)

class CategoryStats {
    var count = 0
    var totalCents = 0
    var maxCents = 0
}

fun JsonObject.string(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString

fun JsonObject.int(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asString?.toIntOrNull()

fun parseOrder(element: JsonElement): Order? {
    if (!element.isJsonObject) return null
    val json = element.asJsonObject
    if (json.string("id").isNullOrEmpty()) return null
    val category = json.string("category")?.takeIf { it.isNotEmpty() } ?: return null
    val amountCents = json.int("amount_cents")?.takeIf { it in 1..1_000_000 } ?: return null
    val status = json.string("status") ?: return null
    if (status != "paid" && status != "shipped" && status != "refunded") return null
    return Order(category, amountCents, status)
}

fun jsonPipeline(input: String): Outcome {
    val orders = JsonParser.parseString(input).asJsonObject.getAsJsonArray("orders")
    var valid = 0
    var invalid = 0
    var refunded = 0
    val byCategory = HashMap<String, CategoryStats>()
    for (element in orders) {
        val order = parseOrder(element)
        if (order == null) {
            invalid++
            continue
        }
        valid++
        if (order.status == "refunded") {
            refunded++
            continue
        }
        val stats = byCategory.getOrPut(order.category) { CategoryStats() }
        stats.count++
        stats.totalCents += order.amountCents
        stats.maxCents = maxOf(stats.maxCents, order.amountCents)
    }

    val categories = JsonArray()
    for ((category, stats) in byCategory.entries.sortedBy { it.key }) {
        categories.add(JsonObject().apply {
            addProperty("category", category)
            addProperty("count", stats.count)
            addProperty("max_cents", stats.maxCents)
            addProperty("total_cents", stats.totalCents)
        })
    }
    val report = JsonObject().apply {
        add("categories", categories)
        addProperty("invalid", invalid)
        addProperty("refunded", refunded)
        addProperty("valid", valid)
    }.toString().toByteArray()

    val ck = checksum(report)
    return Outcome(
        "json_pipeline valid=$valid invalid=$invalid refunded=$refunded bytes=${report.size} ck=$ck",
        ck,
    )
}

// --- log_analyzer ---

class LogEntry(val service: String, val status: Int, val latencyMs: Int)

class AlertStats {
    var alerts = 0
    var errors = 0
    var slow = 0
    var maxLatency = 0
    var sumLatency = 0
}

fun parseLogLine(line: String): LogEntry? {
    val fields = line.split(' ')
    if (fields.size != 6) return null
    val status = fields[3].toIntOrNull()?.takeIf { it >= 0 } ?: return null
    val latencyMs = fields[4].toIntOrNull()?.takeIf { it >= 0 } ?: return null
    return LogEntry(fields[2], status, latencyMs)
}

fun logAnalyzer(input: String): Outcome {
    var parsed = 0
    var malformed = 0
    val byService = HashMap<String, AlertStats>()
    for (line in input.removeSuffix("\n").lineSequence()) {
        val entry = parseLogLine(line)
        if (entry == null) {
            malformed++
            continue
        }
        parsed++
        val isError = entry.status >= 400
        val isSlow = entry.latencyMs >= 200
        if (isError || isSlow) {
            val stats = byService.getOrPut(entry.service) { AlertStats() }
            stats.alerts++
            if (isError) stats.errors++
            if (isSlow) stats.slow++
            stats.maxLatency = maxOf(stats.maxLatency, entry.latencyMs)
            stats.sumLatency += entry.latencyMs
        }
    }

    val report = byService.entries.sortedBy { it.key }.joinToString("\n") { (service, stats) ->
        "$service: errors=${stats.errors} slow=${stats.slow} max_ms=${stats.maxLatency} " +
            "avg_ms=${stats.sumLatency / stats.alerts}"
    }.toByteArray()

    val ck = checksum(report)
    return Outcome(
        "log_analyzer parsed=$parsed malformed=$malformed services=${byService.size} bytes=${report.size} ck=$ck",
        ck,
    )
}

// --- ast_eval ---

sealed interface Token {
    data class Int(val value: kotlin.Int) : Token
    data class Ident(val name: String) : Token
    data class Symbol(val char: Char) : Token
    enum class Keyword : Token { LET, IN, IF, THEN, ELSE }
}

enum class BinaryOp { ADD, SUB, MUL, DIV }

sealed interface Expr {
    data class IntLit(val value: Int) : Expr
    data class Var(val name: String) : Expr
    data class Neg(val operand: Expr) : Expr
    data class Binary(val op: BinaryOp, val lhs: Expr, val rhs: Expr) : Expr
    data class Let(val name: String, val value: Expr, val body: Expr) : Expr
    data class If(val cond: Expr, val then: Expr, val otherwise: Expr) : Expr
}

fun Char.isAsciiDigit() = this in '0'..'9'
fun Char.isAsciiLetter() = this in 'a'..'z' || this in 'A'..'Z'

fun tokenize(line: String): List<Token> {
    val tokens = mutableListOf<Token>()
    var pos = 0
    while (pos < line.length) {
        val start = pos
        val char = line[pos++]
        when {
            char.isWhitespace() -> {}
            char.isAsciiDigit() -> {
                while (pos < line.length && line[pos].isAsciiDigit()) pos++
                tokens += Token.Int(line.substring(start, pos).toInt())
            }
            char.isAsciiLetter() -> {
                while (pos < line.length && (line[pos].isAsciiLetter() || line[pos].isAsciiDigit())) pos++
                tokens += when (val word = line.substring(start, pos)) {
                    "let" -> Token.Keyword.LET
                    "in" -> Token.Keyword.IN
                    "if" -> Token.Keyword.IF
                    "then" -> Token.Keyword.THEN
                    "else" -> Token.Keyword.ELSE
                    else -> Token.Ident(word)
                }
            }
            else -> tokens += Token.Symbol(char)
        }
    }
    return tokens
}

class Parser(line: String) {
    private val tokens = tokenize(line)
    private var pos = 0

    fun parse(): Expr {
        val expr = expr()
        check(pos == tokens.size) { "trailing token: ${peek()}" }
        return expr
    }

    private fun peek(): Token? = tokens.getOrNull(pos)

    private fun next(): Token = checkNotNull(peek()) { "unexpected end of input" }.also { pos++ }

    private fun expect(expected: Token) {
        val token = next()
        check(token == expected) { "expected $expected, got $token" }
    }

    private fun peekSymbol(): Char? = (peek() as? Token.Symbol)?.char

    private fun expr(): Expr = when (peek()) {
        Token.Keyword.LET -> {
            next()
            val name = next()
            check(name is Token.Ident) { "expected an identifier, got $name" }
            expect(Token.Symbol('='))
            val value = expr()
            expect(Token.Keyword.IN)
            Expr.Let(name.name, value, expr())
        }
        Token.Keyword.IF -> {
            next()
            val cond = expr()
            expect(Token.Keyword.THEN)
            val then = expr()
            expect(Token.Keyword.ELSE)
            Expr.If(cond, then, expr())
        }
        else -> add()
    }

    private fun add(): Expr {
        var lhs = mul()
        while (true) {
            val op = when (peekSymbol()) {
                '+' -> BinaryOp.ADD
                '-' -> BinaryOp.SUB
                else -> return lhs
            }
            next()
            lhs = Expr.Binary(op, lhs, mul())
        }
    }

    private fun mul(): Expr {
        var lhs = atom()
        while (true) {
            val op = when (peekSymbol()) {
                '*' -> BinaryOp.MUL
                '/' -> BinaryOp.DIV
                else -> return lhs
            }
            next()
            lhs = Expr.Binary(op, lhs, atom())
        }
    }

    private fun atom(): Expr {
        if (peek() == Token.Keyword.LET || peek() == Token.Keyword.IF) return expr()
        return when (val token = next()) {
            is Token.Int -> Expr.IntLit(token.value)
            is Token.Ident -> Expr.Var(token.name)
            Token.Symbol('-') -> Expr.Neg(atom())
            Token.Symbol('(') -> expr().also { expect(Token.Symbol(')')) }
            else -> error("unexpected token: $token")
        }
    }
}

fun BinaryOp.apply(a: Int, b: Int): Int = when (this) {
    BinaryOp.ADD -> a + b
    BinaryOp.SUB -> a - b
    BinaryOp.MUL -> a * b
    BinaryOp.DIV -> if (b == 0) 0 else a / b
}

fun Expr.isInt(value: Int): Boolean = this is Expr.IntLit && this.value == value

fun foldBinary(op: BinaryOp, lhs: Expr, rhs: Expr): Expr = when {
    lhs is Expr.IntLit && rhs is Expr.IntLit -> Expr.IntLit(op.apply(lhs.value, rhs.value))
    op == BinaryOp.ADD && rhs.isInt(0) -> lhs
    op == BinaryOp.ADD && lhs.isInt(0) -> rhs
    op == BinaryOp.MUL && rhs.isInt(1) -> lhs
    op == BinaryOp.MUL && lhs.isInt(1) -> rhs
    op == BinaryOp.MUL && (lhs.isInt(0) || rhs.isInt(0)) -> Expr.IntLit(0)
    else -> Expr.Binary(op, lhs, rhs)
}

fun fold(expr: Expr): Expr = when (expr) {
    is Expr.IntLit, is Expr.Var -> expr
    is Expr.Neg -> when (val operand = fold(expr.operand)) {
        is Expr.IntLit -> Expr.IntLit(-operand.value)
        else -> Expr.Neg(operand)
    }
    is Expr.Binary -> foldBinary(expr.op, fold(expr.lhs), fold(expr.rhs))
    is Expr.Let -> Expr.Let(expr.name, fold(expr.value), fold(expr.body))
    is Expr.If -> when (val cond = fold(expr.cond)) {
        is Expr.IntLit -> fold(if (cond.value != 0) expr.then else expr.otherwise)
        else -> Expr.If(cond, fold(expr.then), fold(expr.otherwise))
    }
}

fun countNodes(expr: Expr): Int = when (expr) {
    is Expr.IntLit, is Expr.Var -> 1
    is Expr.Neg -> 1 + countNodes(expr.operand)
    is Expr.Binary -> 1 + countNodes(expr.lhs) + countNodes(expr.rhs)
    is Expr.Let -> 1 + countNodes(expr.value) + countNodes(expr.body)
    is Expr.If -> 1 + countNodes(expr.cond) + countNodes(expr.then) + countNodes(expr.otherwise)
}

fun eval(expr: Expr, env: MutableMap<String, Int>): Int = when (expr) {
    is Expr.IntLit -> expr.value
    is Expr.Var -> env[expr.name] ?: 0
    is Expr.Neg -> -eval(expr.operand, env)
    is Expr.Binary -> expr.op.apply(eval(expr.lhs, env), eval(expr.rhs, env))
    is Expr.Let -> {
        val previous = env.put(expr.name, eval(expr.value, env))
        val result = eval(expr.body, env)
        if (previous == null) env.remove(expr.name) else env[expr.name] = previous
        result
    }
    is Expr.If -> eval(if (eval(expr.cond, env) != 0) expr.then else expr.otherwise, env)
}

fun astEval(input: String): Outcome {
    val env = hashMapOf("x" to 7, "y" to 13, "z" to 5)
    var exprs = 0
    var nodes = 0
    var total = 0
    var ck = 0
    for (line in input.lineSequence()) {
        if (line.isEmpty()) continue
        val expr = fold(Parser(line).parse())
        val value = eval(expr, env)
        exprs++
        nodes += countNodes(expr)
        total = (total + abs(value)) and MASK
        ck = mix(ck, value and 0xff)
    }
    return Outcome("ast_eval exprs=$exprs nodes=$nodes val=$total ck=$ck", ck)
}

// --- frame_codec ---

val MAGIC = "EM".toByteArray()
const val HEADER_LENGTH = 7
const val CHECKSUM_LENGTH = 4

fun encodeFrame(id: Int, flags: Int, payloadText: String): ByteArray {
    val payload = payloadText.toByteArray()
    val frame = ByteArray(HEADER_LENGTH + payload.size + CHECKSUM_LENGTH)
    ByteBuffer.wrap(frame)
        .put(MAGIC)
        .put(flags.toByte())
        .putShort(id.toShort())
        .putShort(payload.size.toShort())
        .put(payload)
        .putInt(checksum(frame, frame.size - CHECKSUM_LENGTH))
    return frame
}

fun verifyFrame(frame: ByteArray, id: Int, flags: Int): Boolean {
    val bodyLength = frame.size - CHECKSUM_LENGTH
    if (bodyLength < HEADER_LENGTH) return false
    val buffer = ByteBuffer.wrap(frame)
    return frame[0] == MAGIC[0] &&
        frame[1] == MAGIC[1] &&
        frame[2] == flags.toByte() &&
        buffer.getShort(3) == id.toShort() &&
        (buffer.getShort(5).toInt() and 0xffff) == bodyLength - HEADER_LENGTH &&
        buffer.getInt(bodyLength) == checksum(frame, bodyLength)
}

fun frameCodec(input: String): Outcome {
    var verified = 0
    var b64Bytes = 0
    var ck = 0
    for (line in input.lineSequence()) {
        if (line.isEmpty()) continue
        val (idText, flagsText, payload) = line.split('|', limit = 3)
        val id = idText.toInt()
        val flags = flagsText.toInt()

        val frame = encodeFrame(id, flags, payload)
        val b64 = Base64.getEncoder().encodeToString(frame)
        val hexTag = frame.toHexString(startIndex = frame.size - CHECKSUM_LENGTH)

        if (verifyFrame(Base64.getDecoder().decode(b64), id, flags)) verified++
        b64Bytes += b64.length
        ck = mix(ck, checksum(hexTag.toByteArray()) and 0xff)
    }
    return Outcome("frame_codec frames=$verified b64_bytes=$b64Bytes ck=$ck", ck)
}

// --- entry point ---

fun main(args: Array<String>) {
    if (args.size != 4) {
        System.err.println("usage: MainKt <scenario> <data_path> <warmup> <iters>")
        exitProcess(1)
    }
    val (scenario, dataPath, warmup, iters) = args
    val run: (String) -> Outcome = when (scenario) {
        "json_pipeline" -> ::jsonPipeline
        "log_analyzer" -> ::logAnalyzer
        "ast_eval" -> ::astEval
        "frame_codec" -> ::frameCodec
        else -> {
            System.err.println("unknown scenario: $scenario")
            exitProcess(1)
        }
    }
    val input = File(dataPath).readText()

    for (i in 0..<warmup.toInt()) run(input)
    var acc = 0
    var summary = ""
    repeat(iters.toInt()) {
        val outcome = run(input)
        acc = (acc + outcome.checksum) and MASK
        summary = outcome.summary
    }
    println("$summary acc=$acc")
}
