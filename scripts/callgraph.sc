// Export the internal call graph of a Joern CPG as JSONL, one method per line:
//   {"m": fullName, "n": name, "f": file, "l": line, "e": lineEnd, "c": [[calleeFullName, calleeName]]}
//
// Usage: joern --script callgraph.sc --param cpgPath=cpg.bin --param out=callgraph.jsonl
// Loaded by scripts/graph.py. Operators (<operator>.assignment and friends) are dropped
// here so the graph only holds calls a person would recognise.

import java.io.{BufferedWriter, FileWriter}

@main def exec(cpgPath: String, out: String) = {
  importCpg(cpgPath)

  def esc(s: String): String = {
    val b = new StringBuilder
    Option(s).getOrElse("").foreach {
      case '"'  => b.append("\\\"")
      case '\\' => b.append("\\\\")
      case '\n' => b.append("\\n")
      case '\r' => b.append("\\r")
      case '\t' => b.append("\\t")
      case c if c < ' ' => b.append(f"\\u${c.toInt}%04x")
      case c => b.append(c)
    }
    b.toString
  }

  val w = new BufferedWriter(new FileWriter(out))
  var n = 0
  cpg.method.internal.foreach { m =>
    val callees = m.call.filterNot(_.name.startsWith("<operator>"))
      .map(c => (c.methodFullName, c.name)).distinct.l
    val cs = callees.map { case (f, n) => "[\"" + esc(f) + "\",\"" + esc(n) + "\"]" }.mkString(",")
    val line = m.lineNumber.map(_.toString).getOrElse("-1")
    val end = m.lineNumberEnd.map(_.toString).getOrElse(line)
    w.write("{\"m\":\"" + esc(m.fullName) + "\",\"n\":\"" + esc(m.name) +
      "\",\"f\":\"" + esc(m.filename) + "\",\"l\":" + line + ",\"e\":" + end +
      ",\"c\":[" + cs + "]}\n")
    n += 1
  }
  w.close()
  println(s"### EXPORTED methods=$n out=$out")
}
