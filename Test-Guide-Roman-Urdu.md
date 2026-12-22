# FilesOrbit 0.2.5: chhota Windows test

Ye unsigned **private test build** hai. Sirf apne liye jo copy mili hai woh use karein. Windows ki security settings change na karein. Agar policy setup ko block kare, exact error note karein.

1. Setup kholein. Install se finish tak window, progress aur corners dekhein. **Add to right-click menu** checked rakhein. **Start when I sign in** apni pasand se on/off karein. Install ke baad app `%LOCALAPPDATA%\Programs\FileOrbit` mein milegi. Start menu mein **FilesOrbit** bhi hai.
2. Windows 11 mein fixture PNG par right-click → **Show more options → FilesOrbit**. Windows 10 mein classic menu mein **FilesOrbit** dhoondein. Agar entry na dikhe, Start menu se app khol kar file picker se wahi file chunein; Explorer ka masla alag note karein.
3. File preview ko Explorer se uthta dekhein. Peechay halka blur aur dark tint dekhein; wheel aur file preview sharp rehne chahiye. Chhotay transparent glass wheel par cursor le ja kar neutral highlight check karein, phir Escape aur bahar click dono se close karein. **Convert → JPG**. Seedha **Save As** aana chahiye. Chhotay success popup mein **Open** se nayi *JPG* kholein: 960 × 640, transparent hissa safed. Success popup mein **Done** dabayein; usi PNG par Explorer ke right-click menu se FilesOrbit dobara khol kar dekhein. Wohi route dobara try karein aur **Cancel** dabayein: nayi file nahi banni chahiye.
4. `02-Target.jpg` → **Compress → 200 KB**. Preview ke baad **Compress & Save As**. Export ke Properties mein 200,000 bytes ya kam aur 1920 × 1200 check karein. Asal JPG ko overwrite na karein.
5. Teen sample images select karein → **Combine to PDF**. List mein teesri file ko upar drag karein → **Save As**. PDF mein teen pages usi order mein hone chahiye.
6. `04-Three-Pages.pdf` → **To Images** → `1,3`, PNG, 150 DPI. Aik folder chunein. `p001` aur `p003` dono 1275 × 1650 hone chahiye. **To Word** mein naya DOCX save karein; ALPHA-101 aur CHARLIE-303 ko text ki tarah select karke dekhein. Is setup mein OCR engine bundle nahi kiya gaya, is liye scan ka Word export is test ka hissa nahi.
7. Sign out aur sign in sirf jab aap ready hon. Startup checked ho to tray icon setup ke baad aur dobara sign in par dikhna chahiye; **More → Startup** mein startup off karke phir check karein. Off hone par bhi Explorer se app khulni chahiye. **Settings → Apps → Installed apps → FilesOrbit → Uninstall** se remove karein. Asal aur export files rehni chahiye.


### FilesOrbit 0.2.7
- Image par right-click → **FilesOrbit → Read image text**. Image par text select karein aur **Copy text** dabayein. Original image change nahi hogi.
- Local folder par right-click → **FilesOrbit: Folder tools → ZIP folder**. ZIP usi folder ke saath, parent directory mein save hogi. ZIP pehle se ho to naam mein number lagega.
- Windows 11 par **Show more options** mein FilesOrbit milega.

- Circle mein kisi option par mouse le jaayein. Beech mein likha aayega ke option kya karega.
- Windows Settings mein FilesOrbit uninstall karein. FilesOrbit screen par **Uninstall** ya **Cancel** choose karein. Aapki files, exports aur settings bachengi.


### FilesOrbit 1.0.0
- **F8** dabao. **Screenshot**, **Screen recording** aur **Settings** ke options FilesOrbit logo wali glass ring par khulenge. Tray menu se bhi Capture tools khul sakta hai.
- **Screenshot:** Screen par area drag karo. PNG **Pictures** mein save hoti hai aur copy hoti hai. Preview se editor kholo, crop/pen/highlight karo aur zarurat par **Save a copy** dabao.
- **Screen recording:** Area, screen ya window choose karo. **Stop** ka indicator screen par rahega, magar recorded frame mein nahi. Video **Videos** mein silent AVI ki surat mein save hogi.
- **Settings:** Capture shortcut change karo, ya **Run at sign-in** on/off karo. Windows Settings → Apps → Startup mein **FilesOrbit** dekho.
- Uninstall se aapki files, captures aur exports delete nahi hotay. Agar Windows ne purani app file lock ki ho to FilesOrbit aglay sign-in par cleanup ki ek aur koshish karta hai. Windows Publisher warning ke liye trusted code-signing certificate chahiye.
