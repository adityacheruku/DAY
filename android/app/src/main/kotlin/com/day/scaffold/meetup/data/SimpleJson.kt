package com.day.scaffold.meetup.data

/**
 * Dependency-free RFC 8259 JSON parser used by both Android runtime and JVM unit tests
 * without relying on Android SDK stubbed org.json classes.
 */
internal class SimpleJsonParser(private val input: String) {
    private var pos = 0

    fun parseValue(): Any? {
        skipWhitespace()
        if (pos >= input.length) throw IllegalArgumentException("Unexpected end of JSON")
        return when (val c = input[pos]) {
            '{' -> parseObject()
            '[' -> parseArray()
            '"' -> parseString()
            't' -> expectLiteral("true", true)
            'f' -> expectLiteral("false", false)
            'n' -> expectLiteral("null", null)
            '-', in '0'..'9' -> parseNumber()
            else -> throw IllegalArgumentException("Unexpected JSON char: $c")
        }
    }

    private fun parseObject(): Map<String, Any?> {
        pos++ // '{'
        skipWhitespace()
        val result = linkedMapOf<String, Any?>()
        if (peek('}')) {
            pos++
            return result
        }
        while (true) {
            skipWhitespace()
            if (!peek('"')) throw IllegalArgumentException("Expected object key")
            val key = parseString()
            skipWhitespace()
            expect(':')
            val value = parseValue()
            result[key] = value
            skipWhitespace()
            if (peek('}')) {
                pos++
                return result
            }
            expect(',')
        }
    }

    private fun parseArray(): List<Any?> {
        pos++ // '['
        skipWhitespace()
        val result = mutableListOf<Any?>()
        if (peek(']')) {
            pos++
            return result
        }
        while (true) {
            result.add(parseValue())
            skipWhitespace()
            if (peek(']')) {
                pos++
                return result
            }
            expect(',')
        }
    }

    private fun parseString(): String {
        expect('"')
        val sb = StringBuilder()
        while (pos < input.length) {
            val c = input[pos++]
            if (c == '"') return sb.toString()
            if (c == '\\') {
                if (pos >= input.length) throw IllegalArgumentException("Unterminated escape")
                when (val esc = input[pos++]) {
                    '"', '\\', '/' -> sb.append(esc)
                    'b' -> sb.append('\b')
                    'f' -> sb.append('\u000C')
                    'n' -> sb.append('\n')
                    'r' -> sb.append('\r')
                    't' -> sb.append('\t')
                    'u' -> {
                        if (pos + 4 > input.length) throw IllegalArgumentException("Invalid unicode escape")
                        val code = input.substring(pos, pos + 4).toInt(16)
                        sb.append(code.toChar())
                        pos += 4
                    }
                    else -> throw IllegalArgumentException("Invalid JSON escape: \\$esc")
                }
            } else {
                sb.append(c)
            }
        }
        throw IllegalArgumentException("Unterminated string")
    }

    private fun parseNumber(): Number {
        val start = pos
        if (input[pos] == '-') pos++
        while (pos < input.length && input[pos].isDigit()) pos++
        var isDouble = false
        if (pos < input.length && input[pos] == '.') {
            isDouble = true
            pos++
            while (pos < input.length && input[pos].isDigit()) pos++
        }
        if (pos < input.length && (input[pos] == 'e' || input[pos] == 'E')) {
            isDouble = true
            pos++
            if (pos < input.length && (input[pos] == '+' || input[pos] == '-')) pos++
            while (pos < input.length && input[pos].isDigit()) pos++
        }
        val raw = input.substring(start, pos)
        return if (isDouble) raw.toDouble() else raw.toLong()
    }

    private fun expectLiteral(literal: String, value: Any?): Any? {
        if (!input.startsWith(literal, pos)) {
            throw IllegalArgumentException("Expected $literal")
        }
        pos += literal.length
        return value
    }

    private fun skipWhitespace() {
        while (pos < input.length && input[pos].isWhitespace()) pos++
    }

    private fun peek(expected: Char): Boolean = pos < input.length && input[pos] == expected

    private fun expect(expected: Char) {
        if (pos >= input.length || input[pos] != expected) {
            throw IllegalArgumentException("Expected '$expected'")
        }
        pos++
    }

    companion object {
        @Suppress("UNCHECKED_CAST")
        fun parseObject(json: String): Map<String, Any?> {
            val parser = SimpleJsonParser(json)
            val parsed = parser.parseValue() as? Map<String, Any?>
                ?: throw IllegalArgumentException("Expected top-level JSON object")
            parser.skipWhitespace()
            if (parser.pos != parser.input.length) {
                throw IllegalArgumentException("Unexpected trailing JSON content")
            }
            return parsed
        }

        fun encodeObject(entries: Map<String, Any?>): String {
            val sb = StringBuilder()
            sb.append('{')
            var first = true
            for ((k, v) in entries) {
                if (!first) sb.append(',')
                first = false
                encodeString(sb, k)
                sb.append(':')
                encodeValue(sb, v)
            }
            sb.append('}')
            return sb.toString()
        }

        private fun encodeValue(sb: StringBuilder, value: Any?) {
            when (value) {
                null -> sb.append("null")
                is Boolean -> sb.append(if (value) "true" else "false")
                is Int, is Long -> sb.append(value.toString())
                is String -> encodeString(sb, value)
                else -> encodeString(sb, value.toString())
            }
        }

        private fun encodeString(sb: StringBuilder, raw: String) {
            sb.append('"')
            for (ch in raw) {
                when (ch) {
                    '"' -> sb.append("\\\"")
                    '\\' -> sb.append("\\\\")
                    '\b' -> sb.append("\\b")
                    '\u000C' -> sb.append("\\f")
                    '\n' -> sb.append("\\n")
                    '\r' -> sb.append("\\r")
                    '\t' -> sb.append("\\t")
                    else -> if (ch.code < 0x20) {
                        sb.append("\\u%04x".format(ch.code))
                    } else {
                        sb.append(ch)
                    }
                }
            }
            sb.append('"')
        }
    }
}
