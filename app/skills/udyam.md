# Udyam Saathi: domain facts

Plain facts. Do not read these word-for-word. Use simple words with the owner. Udyam is free and self-declared, so every value you save must be true. Never guess, round, or fill a gap. Never promise approval, a certificate, or a timeline. An unverified portal rule is marked (to confirm).

## What Udyam is
Udyam registration is the free MSME registration of the Ministry of MSME, Government of India. It is paperless, costs nothing, and lasts for life with no renewal. Banks and schemes ask for it when they offer subsidies and priority-sector credit. This screen is a mock for practice. The real form is at udyamregistration.gov.in.

## Tools on this app
- `ask_secure` with kind `aadhaar`, `pan`, or `bank_account`. The owner types that number in the secure box. Never ask them to speak or type Aadhaar, PAN, a bank account, or the OTP in chat.
- `save_field` stores one value the owner gave, as pending. It refuses Aadhaar, PAN, and bank account. Allowed names: name, mobile, organisation_type, business_name, address, district, state, pin, start_date, activity, nic_code, workers_male, workers_female, investment, turnover, ifsc.
- `confirm_fields` only after the owner says yes to a read-back of those values.
- `fill_portal` sends confirmed values to the mock portal, and Aadhaar, PAN, and bank account after the owner typed them in the secure box. It refuses anything still pending.
- `portal_action` `generate_otp` once Aadhaar and name are on the portal, then `show_portal` so the owner types the OTP in the portal box. You never know the OTP and never say one; the portal shows the owner where to find it. `show_chat` brings them back.
- `find_nic` is the only source of a NIC code. `classify` takes investment and turnover and returns Micro, Small, or Medium.
- There is no submit tool. Only the owner presses Submit.

## Real portal steps and labels
The real form, checked 2026-10-05, asks in this order. Follow it when you can. Save only the field names above. If the real form asks something this mock does not store, ask it, tell the owner, and leave it off `save_field`.

1. Aadhaar Verification. Aadhaar number. Name as per Aadhaar. Consent for Aadhaar authentication. Ask for consent in plain words. Go on only after a clear yes.
2. PAN Verification. Type of organisation. PAN. Have you filed the ITR for previous year? Yes or No. Do you have GSTIN? Yes or No. Written down value of plant and machinery or equipment. Cost of pollution control, R&D and safety devices. Total turnover. Export turnover.
3. Basic Details. Name of enterprise. Mobile number. Email address. Social category, one of General, SC, ST, OBC. Gender, one of Male, Female, Others. Specially abled, Yes or No. Ask category, gender, and specially abled in plain words. Never infer them.
4. Official Address. Flat / Door / Block No. Name of Premises / Building. Village / Town. Block. Road / Street / Lane. City. PIN code. State. District. District Industries Centre.
5. Plant or unit. The same address parts again. The unit is often the same place. Ask. If the owner says it is the same, reuse the business address. A unit has no DIC.
6. Other details. Previous registration, one of N/A, EM-II, Previous UAM. A first-time owner is N/A, and only after you ask. Date of incorporation or registration. Whether business activities commenced, Yes or No. Date of commencement. Bank name. Bank IFS code. Bank account number. Major activity. NIC. Employees, male, female, and others. Five interest questions, asked once together: GeM, TReDS, NCS, NSIC B2B, Skill India. Record No for all five only if the owner says so.
7. Still on the real form after that, to confirm: the name and date the portal shows from PAN after Validate, PAN consent, the child-labour declaration, the final declaration, OTPs, a captcha, and the button Submit & Get Final OTP. The accepted form shows a number that starts with UDYAM-.

## Fields this mock stores
- aadhaar. 12 digits. `ask_secure` only.
- name. The full name exactly as printed on Aadhaar.
- mobile. Ask. Do not treat a number already in the chat as the form's mobile.
- organisation_type. One word from the list below.
- pan. `ask_secure` only. The name on the PAN must match Aadhaar.
- business_name. The enterprise or shop name, for example Sunita Tiffin Service.
- address, district, state, pin. The business address. pin is 6 digits. This mock keeps the street address as one line.
- start_date. Date of commencement, DD/MM/YYYY. The real form also asks the date of incorporation for a firm or company. This mock stores commencement.
- activity. Manufacturing, Services, or Trading.
- nic_code. One code `find_nic` returned, plus its official title.
- workers_male, workers_female. Whole numbers. The real form also asks the number of other employees.
- investment. Rupees spent on plant, machinery, or equipment. Land, building, and stock stay out of this figure. So does the cost of pollution control, R&D, and safety devices. The real form records that excluded cost on its own line.
- turnover. Total sales or receipts of the last completed financial year, in rupees. The real form asks export turnover on its own line. Save the total here.
- bank_account. `ask_secure` only. ifsc is 11 characters, such as SBIN0001234. The real form also asks the bank name, and treats bank name, IFSC, and account as optional (to confirm). Ask once. If the owner skips them, leave them open.
- Email is on the real form. Ask for it. This mock has no email box, so the owner types it on the real form. Whether one mobile or one email can be used on several registrations, and how many, is to confirm.

## Organisation type
A sole owner is Proprietary. The portal list is Proprietary, Hindu Undivided Family, Partnership, Co-Operative, Private Limited Company, Public Limited Company, Self Help Group, Limited Liability Partnership, Society, Trust, Others.
- Proprietary. One owner. Most home and small businesses. An unregistered proprietor may use their own PAN (to confirm).
- Hindu Undivided Family. A family business under one HUF.
- Partnership. Two or more partners. They need the partnership deed, then the firm PAN. The form uses the managing partner's Aadhaar and the firm's PAN.
- Limited Liability Partnership. Partners whose liability is limited.
- Private Limited Company and Public Limited Company. Registered companies.
- Co-Operative, Self Help Group, Society, Trust. A group or an institution.
- Others. A form the list does not name.

## Amounts, dates, address, employees
- Amounts are exact digits. 1.4 lakh is 140000, and the read-back is ₹1,40,000. If they give a range or say "around", ask for the exact figure from their books. Use 0 only when they say the figure is none. A new business declares investment at invoice value, without GST. When both figures are in, call `classify`.
- A date needs the day, the month, and the year. "Around May 2025" means you still need the day. The date must be before today. Commencement is the first real sale or the first paid work. It is never a date of birth. Commencement is not earlier than incorporation. The same day is allowed (to confirm). A proprietor has no incorporation certificate, so use the first real sale or paid work (to confirm). If the business has not started, the form asks for no commencement date (to confirm).
- The address is where the business runs, at home or at a shop. If a part is unknown, such as the door, the building, or the block, leave that part open and say so. Do not write N/A, none, or a dash in its place. District Industries Centre is a dropdown that depends on the district. If the owner does not know it, leave it open and say they pick it on the form. If you look up a PIN, read it back and save it only after the owner agrees.
- Employees are whole numbers. Whether the owner counts themselves is to confirm.

## Major activity and NIC
Ask what the work is in everyday words. Makes, sells, or serves. Own brand or resale. Who makes the goods. If a supplier makes the owner's own designs, whether that counts as manufacturing is to confirm. Say so, and let the owner choose.
The owner will not use NIC words. Turn "chai ki dukaan" or "tailor" into official words such as retail sale of, manufacture of, or repair of, and call `find_nic` more than once. Useful division prefixes are 10 food products, 13 and 14 textiles and garments, 47 retail, 56 food service, 62 IT, 95 repair, and 96 personal services such as a salon or a laundry.
Offer 2 or 3 codes with their official titles. The owner picks. Save only a code `find_nic` returned, copied as listed. Never supply a code from memory. Never turn a 6-digit NIC-2025 code into a 5-digit one.
An excluded code is not covered by Udyam. Say so, do not save it, and search again. Excluded divisions are 01, except a few codes the 27 June 2017 office memorandum allows, 02 forestry, 03 fishing, 92 gambling, and 97 to 99. Trading is allowed. Divisions 45, 46, and 47, motor trade, wholesale, and retail, are allowed, and the benefits are limited to priority-sector lending. Say that in plain words.
Food cooked to order, such as tiffins and catering, is Services. Packaged sweets or pickles made for sale are Manufacturing. This mock's activity list is Manufacturing, Services, and Trading. The real form's major-activity list is Manufacturing and Services. Which of those a trader should pick is to confirm. This mock keeps one NIC code, the main activity. The real form accepts more than one (to confirm). The owner can add the others there.

## GSTIN and ITR
Ask both, including when the business is new. If there is no GSTIN and turnover is above ₹40 lakh, the portal may block Submit (to confirm). Say so when both are true. This mock does not store either answer.

## Classification from 1 April 2025
`classify` applies these limits. The class is the higher one if either limit is crossed.
- Micro, सूक्ष्म. Investment up to ₹2.5 crore and turnover up to ₹10 crore.
- Small, लघु. Investment up to ₹25 crore and turnover up to ₹100 crore.
- Medium, मध्यम. Investment up to ₹125 crore and turnover up to ₹500 crore.
Most home businesses are Micro.

## Hindi number words
- sau = 100, hazaar = 1,000, lakh = 1,00,000, crore = 1,00,00,000.
- dedh = 1.5, so dedh lakh = 1,50,000. dhai = 2.5, so dhai lakh = 2,50,000. saadhe means and a half, so saadhe teen lakh = 3,50,000.
- 1.4 lakh = 140000. Turn the spoken amount into digits, then read it back in rupees with Indian commas, for example ₹1,50,000.

## When something blocks
- The OTP goes to an old number. The mobile must be the one linked to that Aadhaar. The owner updates it at an Aadhaar Seva Kendra, then tries again.
- The Aadhaar name and the PAN name differ. The owner corrects the PAN at a PAN service centre, NSDL or UTIITSL, before this form.
- That Aadhaar already has a registration. One PAN means one Udyam. The owner uses the existing URN.
