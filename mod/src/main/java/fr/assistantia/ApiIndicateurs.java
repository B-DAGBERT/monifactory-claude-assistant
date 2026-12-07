package fr.assistantia;

import java.lang.reflect.Method;

/** Signatures publiques des mods facultatifs. Résolues une fois par adaptateur. */
final class ApiIndicateurs {
    static Class<?> type(String nom) {
        try {
            return Class.forName(nom, false, ApiIndicateurs.class.getClassLoader());
        } catch (ClassNotFoundException | LinkageError absent) {
            return null;
        }
    }

    static Method methode(Class<?> type, String nom, Class<?>... arguments) {
        if (type == null) return null;
        for (var arg : arguments) if (arg == null) return null;
        try {
            return type.getMethod(nom, arguments);
        } catch (ReflectiveOperationException | LinkageError absent) {
            return null;
        }
    }

    static boolean est(Object o, Class<?> type) {
        return type != null && type.isInstance(o);
    }

    static Object lire(Method methode, Object cible, Object... arguments)
            throws ReflectiveOperationException {
        if (methode == null) throw new NoSuchMethodException("API d’indicateur absente");
        return methode.invoke(cible, arguments);
    }

    static long nombre(Method m, Object o) throws ReflectiveOperationException {
        return ((Number) lire(m, o)).longValue();
    }

    private ApiIndicateurs() {}
}
