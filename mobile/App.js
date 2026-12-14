import React, { useState, useRef, useEffect } from "react";
import {
  SafeAreaView,
  ScrollView,
  View,
  Text,
  TextInput,
  Pressable,
  Alert,
  StyleSheet,
  Platform,
} from "react-native";
import * as secrets from "expo-secure-store";
import * as alerts from "expo-notifications";

alerts.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});
function Button({ text, onPress }) {
  return (
    <Pressable style={s.button} onPress={onPress}>
      <Text style={s.white}>{text}</Text>
    </Pressable>
  );
}
const storage = "niriksh.staff.v1";
export default function App() {
  const [session, login] = useState(null),
    [site, selectSite] = useState("store-hyd"),
    [url, server] = useState(""),
    [key, token] = useState(""),
    [jobs, show] = useState([]),
    [status, setStatus] = useState("Sign in with your staff key"),
    [pending, update] = useState([]);
  const seen = useRef(new Set()),
    lock = useRef(false),
    outbox = useRef([]),
    generation = useRef(0);
  async function save(items) {
    await secrets.setItemAsync("actions", JSON.stringify(items));
    outbox.current = items;
    update(items);
  }
  useEffect(() => {
    (async () => {
      const raw = await secrets.getItemAsync(storage);
      if (raw) {
        outbox.current = JSON.parse(
          (await secrets.getItemAsync("actions")) || "[]",
        );
        update(outbox.current);
        login(JSON.parse(raw));
      }
    })().catch(() => setStatus("Unable to restore account"));
  }, []);
  async function request(user, path, action) {
    const ctrl = new AbortController(),
      timer = setTimeout(() => ctrl.abort(), 9000);
    try {
      const res = await fetch(user.url + "/ops/live" + path, {
        signal: ctrl.signal,
        method: action ? "POST" : "GET",
        headers: {
          "X-Niriksh-Store": user.site,
          Authorization: "Bearer " + user.key,
          "Content-Type": "application/json",
        },
        body: action ? JSON.stringify(action) : undefined,
      });
      if (!res.ok)
        throw Error(
          [409, 403, 404].includes(res.status)
            ? "Task changed. Review before discarding an action."
            : res.status === 401
              ? "Access key expired"
              : "Connection unavailable",
        );
      return await res.json();
    } finally {
      clearTimeout(timer);
    }
  }
  async function sync(user) {
    if (lock.current) return;
    const g = generation.current;
    lock.current = true;
    try {
      const data = await request(user, "");
      if (g !== generation.current) return;
      show(data.jobs);
      for (const j of data.jobs.filter((t) =>
        ["assigned", "reopened"].includes(t.status),
      )) {
        const id = j.id + j.changed;
        if (!seen.current.has(id)) {
          seen.current.add(id);
          alerts
            .scheduleNotificationAsync({
              content: {
                title: "Niriksh · " + j.priority,
                body: "A store task needs your attention.",
              },
              trigger: null,
            })
            .catch(() => {});
        }
      }
      while (outbox.current.length) {
        const [a, ...rest] = outbox.current;
        const job = data.jobs.find((t) => t.id === a.id);
        if (!job) throw Error("Assignment changed. Review the pending action.");
        if (job.changed === a.expected) await request(user, "/jobs/" + a.id, a);
        else if (!(
          (a.action === "accept" && job.status === "working") ||
          (a.action === "complete" &&
            ["checking", "verified"].includes(job.status))
        ))
          throw Error("Task changed. Review the pending action.");
        if (g !== generation.current) return;
        await save(rest);
      }
      setStatus("Connected · " + data.staff);
    } catch (e) {
      setStatus(e.message + " · Retrying");
    } finally {
      lock.current = false;
    }
  }
  useEffect(() => {
    if (!session) return;
    void sync(session);
    const timer = setInterval(() => sync(session), 5000);
    return () => clearInterval(timer);
  }, [session]);
  async function connect() {
    try {
      const user = {
        site: site.trim(),
        url: url.trim().replace(/\/$/, ""),
        key: key.trim(),
      };
      if (!/^https:\/\/[\w.-]+(:\d+)?$/.test(user.url) || !user.key)
        throw Error("Use your HTTPS store address and key");
      const data = await request(user, "");
      if (data.role !== "staff" || !data.staff)
        throw Error("Use a personal staff key");
      await secrets.setItemAsync(storage, JSON.stringify(user));
      token("");
      login(user);
      if (Platform.OS === "android")
        await alerts.setNotificationChannelAsync("default", {
          name: "Tasks",
          importance: alerts.AndroidImportance.HIGH,
        });
      await alerts.requestPermissionsAsync();
    } catch (e) {
      setStatus(e.message);
    }
  }
  async function enqueue(j) {
    if (lock.current || outbox.current.some((a) => a.id === j.id)) return;
    lock.current = true;
    try {
      await save([
        ...outbox.current,
        {
          id: j.id,
          expected: j.changed,
          action: j.status === "working" ? "complete" : "accept",
        },
      ]);
    } catch {
      setStatus("Could not save action");
    } finally {
      lock.current = false;
    }
    void sync(session);
  }
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: "#f4f6ef" }}>
      <ScrollView contentContainerStyle={{ padding: 24, paddingTop: 60 }}>
        <Text style={s.heading}>Niriksh / Staff</Text>
        <Text style={s.text}>{status}</Text>
        {!session ? (
          <>
            <TextInput
              style={s.card}
              autoCapitalize="none"
              placeholder="https://store.example"
              value={url}
              onChangeText={server}
            />
            <TextInput
              style={s.card}
              autoCapitalize="none"
              placeholder="Store ID"
              value={site}
              onChangeText={selectSite}
            />
            <TextInput
              style={s.card}
              secureTextEntry
              placeholder="Personal access key"
              value={key}
              onChangeText={token}
            />
            <Button text="Connect" onPress={connect} />
          </>
        ) : (
          <>
            {!!pending.length && (
              <Button
                text={"Review pending actions · " + pending.length}
                onPress={() =>
                  Alert.alert(
                    "Discard first pending action?",
                    pending[0].action + " · " + pending[0].id,
                    [
                      { text: "Keep" },
                      {
                        text: "Discard",
                        onPress: () => {
                          if (!lock.current) void save(outbox.current.slice(1));
                        },
                      },
                    ],
                  )
                }
              />
            )}
            {jobs.length === 0 && (
              <Text style={s.text}>No tasks assigned yet.</Text>
            )}
            {jobs.map((j) => (
              <View key={j.id} style={s.card}>
                <Text style={s.text}>
                  {j.priority} · {j.status}
                </Text>
                <Text style={s.title}>{j.title}</Text>
                <Text style={s.text}>{j.source}</Text>
                {pending.some((a) => a.id === j.id) ? (
                  <Text>Saved for sync</Text>
                ) : (
                  ["assigned", "working", "reopened"].includes(j.status) && (
                    <Button
                      text={j.status === "working" ? "Mark complete" : "Accept"}
                      onPress={() => enqueue(j)}
                    />
                  )
                )}
              </View>
            ))}
            <Button
              text="Sign out"
              onPress={async () => {
                if (pending.length || lock.current) {
                  setStatus("Finish syncing before signing out");
                  return;
                }
                generation.current++;
                await secrets.deleteItemAsync(storage);
                login(null);
                show([]);
                seen.current.clear();
                setStatus("Signed out");
              }}
            />
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}
const s = StyleSheet.create({
  heading: { fontSize: 28, fontWeight: "700", color: "#14483c" },
  title: { fontSize: 19, fontWeight: "600" },
  text: { color: "#41685b", marginVertical: 9 },
  card: {
    backgroundColor: "#fff",
    padding: 18,
    borderRadius: 18,
    marginVertical: 7,
  },
  button: {
    backgroundColor: "#164c40",
    borderRadius: 14,
    padding: 16,
    marginVertical: 10,
  },
  white: { color: "white", fontWeight: "600", textAlign: "center" },
});
