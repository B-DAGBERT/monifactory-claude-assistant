// Simule uniquement les collections Java utilisées pour rapprocher les objets de deux relevés.
class References extends Map {
  keySet() { return [...this.keys()] }
  containsKey(objet) { return this.has(objet) }
}
module.exports = {
  'java.util.Collections': { singletonMap: (objet, valeur) => [[objet, valeur]] },
  'java.util.WeakHashMap': References,
  'java.util.IdentityHashMap': References
}
