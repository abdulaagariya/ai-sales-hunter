# AI Sales Hunter: Daily Use Guide (Hinglish)

Yeh guide batata hai ki Demo Electronics ka AI Sales Hunter roz kaise use karna hai. Sab kuch aapke apne PC par chalta hai. Customer data bahar nahi jaata.

---

## 1. System start aur band karna

**Start:**
1. Project folder kholiye.
2. **`START.bat`** par double-click kijiye.
3. 10–60 second rukiye. Browser apne aap **http://localhost:5173** khol dega.
4. Apna username aur password daal kar **Sign in** kijiye.

> PC restart ke baad bhi yahi file chalaiye. Agar local AI (Ollama) start nahi hota, system phir bhi chalega, bas messages aapke templates se banenge.

**Band karna:** **`STOP.bat`** par double-click kijiye.

**Pehli baar:** login page par admin account banaiye. Strong password chuniye (kam se kam 10 characters, letter + number). Aasaan ya "default" password allowed nahi hai. Agar account aisa password use kar raha ho, system pehle password badalne ko bolega.

---

## 2. Pehle demo data hatao (bahut zaroori)

Agar upar **orange "DEMO" banner** dikh raha hai, toh system mein nakli (fictional) businesses hain. Real kaam shuru karne se pehle:

**Settings → Backups & demo data → "Delete all demo data" → "Yes, delete…"**

Sirf demo records delete hote hain. Aapka real data safe rehta hai. Demo businesses ko kabhi message nahi bheja ja sakta.

---

## 3. Roz ka kaam (daily routine)

### Subah: Dashboard dekho
- **Dashboard Overview** par HOT leads, qualified leads aur **follow-ups due** dikhte hain.
- Saare numbers real database se aate hain.

### Naye businesses dhoondo
| Kaise | Kahan |
|---|---|
| Map se (OpenStreetMap) | **Business Hunter → Find businesses**. Category aur area chuno. Pehle **Preview**, phir **Find & save**. |
| Kisi company ki website se | **Business Hunter → Analyse a company website**. URL daalo, **Analyse**, phir **Save to CRM**. |
| Apni Excel/CSV list se | **Business Discovery → Import a CSV list**. Template download karo, file upload karo, **Preview**, phir **Import**. |
| Haath se (manual) | **Business Discovery → Add a business manually** |

> Sirf public business contact details daaliye. Kabhi bhi number ya email apne se mat banaiye.

### Contacts check karo
- **Contact Intelligence → Check official websites**: business ki apni website se published phone, WhatsApp aur email confirm hote hain.
- Map wale businesses mein aksar phone nahi hota. Yahi step unhe useful banata hai.

### Leads ko score karo
- **AI Sales Agents → Score all leads** (ya Lead Management mein **Re-score all leads**).
- Score 0–100: **HOT 75+**, **WARM 40–74**, **COLD 40 se kam**.
- Business profile kholo, **"Lead score explained"** mein har point ka reason likha hai.

---

## 4. WhatsApp message bhejna (step by step)

**Ek baar ka setup:** Settings → WhatsApp & messaging. Business WhatsApp number daalo aur confirmation tick karo (yeh dedicated **WhatsApp Business** number hai, personal nahi). Save karo.

**Har message ke liye:**
1. **WhatsApp Outreach → Compose**, business ke saamne **Compose** dabao.
2. Upar dekho: **"Outreach allowed"** ya **"Permission request only"**.
   - Agar business ne abhi WhatsApp par permission (opt-in) nahi di hai, toh sirf **permission request** bhej sakte ho. Ya business email par introduction bhejo.
3. Language (English / Arabic / Hindi) aur purpose chuno. **Written by: Your template** sabse safe hai.
4. **Write new draft** dabao. Text padho, zaroorat ho toh edit karo.
   - AI draft ho toh **"I reviewed it, approve"** dabana zaroori hai.
   - **Hindi AI drafts par bharosa mat karo.** Hindi ke liye apna template use karo.
5. **Open WhatsApp chat** dabao. WhatsApp mein message ready hoga. **Send aap khud dabaoge.**
6. Wapas aakar **"I pressed Send"** dabao. System apne aap follow-up schedule kar deta hai.
7. Jab reply aaye: **Record reply** → Interested / Gave permission / Not interested / Asked to stop.
   - "Asked to stop" (STOP) dabate hi us business ke saare contacts block ho jaate hain aur follow-ups cancel ho jaate hain.

> Ek din mein limited chats (default 30) khul sakti hain, taaki bulk messaging na ho.

---

## 5. Follow-ups

- **Follow-up Manager → Due now**: aaj ke aur overdue follow-ups.
- **Prepare message** dabao. Draft template se ban jaata hai (pichle message ki language aur channel mein). Phir composer mein upar wale steps follow karo.
- Kaam ho gaya? **Done**. Date badalni hai? **Reschedule**.
- Reply, "not interested" ya opt-out par follow-ups apne aap ruk jaate hain.

---

## 6. Business profile aur notes

Kisi bhi business ka naam click karo, poori jaankari ek page par milti hai:
- Contacts (kahan se mile, kab confirm hue)
- Consent (WhatsApp permission ka record)
- Score ka explanation aur AI analysis
- **Products to offer**: apne catalog ke matching products
- **Activity timeline**: sab kuch tareekh ke saath. Call ke baad **Add note** se note likho.

---

## 7. Product catalog

- **Product Catalog → Sync now**: store.example.com ke public products (sirf padhna, website par kuch change nahi hota).
- **Use catalog brands in lead scoring**: in brands ki baat karne wale leads ka score badhta hai.

---

## 8. Backup (data safe rakho)

- **Dashboard par "Backup now"** dabao. Roz start par ek automatic backup bhi banta hai.
- Hafte mein ek baar backup ko **USB ya Google Drive** par copy karo:
  1. Settings → Backups & demo data mein folder ka path dekho.
  2. File Explorer mein woh folder kholo, sabse naya `saleshunter-….db` file copy karo.
  3. USB mein paste karo, ya drive.google.com → **New → File upload**.
- Backup mein customer data hota hai. Kisi ko email ya share mat karo.

---

## 9. Kuch zaroori niyam (rules)

- Message **hamesha aap khud bhejte ho**. System kabhi apne aap nahi bhejta.
- Prices, discounts, stock ya "authorised distributor" jaisi baatein message mein mat likho, jab tak 100% sach na ho.
- STOP / opt-out ka hamesha respect karo. System block kar deta hai, use unblock mat karo jab tak business khud dobara permission na de.
- Sirf public business details use karo. Kisi ki personal email ya personal number mat daalo.

---

## 10. Problem aaye toh

| Problem | Solution |
|---|---|
| Browser mein page nahi khulta | `START.bat` dobara chalao. Do "AI Sales Hunter" windows khuli rehni chahiye. |
| "Ollama not running" | Start menu se **Ollama** kholo, ya START file dobara chalao. AI ke bina templates kaam karte rahenge. |
| AI bahut slow hai | Settings → Local AI mein **qwen2.5:3b** chuno (weak PC ke liye). |
| Password bhool gaye | Terminal mein: `.venv\Scripts\python scripts\reset_admin_password.py admin` |
| Galti se kuch delete ho gaya | [Backup & restore](BACKUP_AND_RESTORE.md) guide follow karo. |
