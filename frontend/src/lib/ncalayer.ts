export async function signWithNcaLayer(
  base64Data: string,
  timeoutMs = 120_000
): Promise<string> {
  return new Promise((resolve, reject) => {
    let settled = false;
    const ws = new WebSocket("wss://127.0.0.1:13579/");

    const finish = (fn: () => void) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      fn();
    };

    const timer = setTimeout(() => {
      finish(() => {
        try {
          ws.close();
        } catch {
          // ignore
        }
        reject(new Error("Превышено время ожидания подписи в NCALayer"));
      });
    }, timeoutMs);

    ws.onopen = () => {
      ws.send(
        JSON.stringify({
          module: "kz.gov.pki.knca.commonUtils",
          method: "createCMSSignatureFromBase64",
          args: ["PKCS12", "SIGNATURE", base64Data, true],
        })
      );
    };

    ws.onmessage = (event) => {
      try {
        const res = JSON.parse(event.data);
        if (res.code === "200" && res.responseObject) {
          finish(() => {
            ws.close();
            resolve(res.responseObject);
          });
        } else if (res.code && res.code !== "200") {
          finish(() => {
            ws.close();
            reject(new Error(res.message || `NCALayer error ${res.code}`));
          });
        }
      } catch (e) {
        finish(() => {
          ws.close();
          reject(e);
        });
      }
    };

    ws.onerror = () => {
      finish(() => {
        reject(new Error("Не удалось подключиться к локальному NCALayer (127.0.0.1:13579)"));
      });
    };

    ws.onclose = () => {
      finish(() => {
        reject(new Error("Соединение с NCALayer закрыто до завершения подписания"));
      });
    };
  });
}
