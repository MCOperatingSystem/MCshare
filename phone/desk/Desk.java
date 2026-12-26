// SPDX-License-Identifier: GPL-2.0-or-later
import java.io.*;
import java.lang.reflect.*;
import java.util.*;

/** The torrent engine on a computer, for trying the phone app there: one call per line, "name BASE64 BASE64 ...". */
public class Desk {
    public static void main(String[] a) throws Exception {
        PrintStream out = System.out;
        System.setOut(System.err);
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
        for (String line; (line = in.readLine()) != null; ) {
            String[] w = line.split(" ", -1);
            String[] args = new String[w.length - 1];
            for (int i = 1; i < w.length; i++) args[i - 1] = new String(Base64.getDecoder().decode(w[i]), "UTF-8");
            String said;
            try {
                Class<?>[] kinds = new Class<?>[args.length];
                Arrays.fill(kinds, String.class);
                Object r = Class.forName("org.mcos.share.Engine").getMethod(w[0], kinds).invoke(null, (Object[]) args);
                said = "+" + (r == null ? "" : r);
            } catch (InvocationTargetException e) { said = "-" + e.getCause(); } catch (Exception e) { said = "-" + e; }
            out.println(Base64.getEncoder().encodeToString(said.getBytes("UTF-8")));
            out.flush();
        }
        System.exit(0);
    }
}
