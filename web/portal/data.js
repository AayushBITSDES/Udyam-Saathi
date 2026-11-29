/* Practice Udyam portal: field definitions, states, demo data, shared state.
   Accepted messages: fill, action (generate_otp | validate_pan | add_plant), reset.
   Nothing in a message can submit the form. */
"use strict";

const FIELD = {
  aadhaar: { id: "f-aadhaar", kind: "aadhaar" },
  name: { id: "f-name", kind: "text" },
  organisation_type: { id: "f-organisation_type", kind: "select" },
  pan: { id: "f-pan", kind: "pan" },
  pan_name: { id: "f-pan_name", kind: "text" },
  pan_dob: { id: "f-pan_dob", kind: "text" },
  itr_filed: { id: "f-itr_filed", kind: "radio" },
  gstin: { id: "f-gstin", kind: "radio" },
  investment: { id: "f-investment", kind: "money" },
  turnover: { id: "f-turnover", kind: "money" },
  mobile: { id: "f-mobile", kind: "text" },
  email: { id: "f-email", kind: "text" },
  social_category: { id: "f-social_category", kind: "radio" },
  gender: { id: "f-gender", kind: "radio" },
  divyang: { id: "f-divyang", kind: "radio" },
  business_name: { id: "f-business_name", kind: "text" },
  address_flat: { id: "f-address_flat", kind: "text" },
  address_premises: { id: "f-address_premises", kind: "text", opt: true },
  address_village: { id: "f-address_village", kind: "text" },
  address_block: { id: "f-address_block", kind: "text", opt: true },
  address_road: { id: "f-address_road", kind: "text", opt: true },
  address_city: { id: "f-address_city", kind: "text" },
  pin: { id: "f-pin", kind: "text" },
  state: { id: "f-state", kind: "select" },
  district: { id: "f-district", kind: "select" },
  incorporation_date: { id: "f-incorporation_date", kind: "text" },
  start_date: { id: "f-start_date", kind: "text" },
  bank_name: { id: "f-bank_name", kind: "text" },
  ifsc: { id: "f-ifsc", kind: "upper" },
  bank_account: { id: "f-bank_account", kind: "bank" },
  activity: { id: "f-activity", kind: "radio" },
  nic_code: { id: "f-nic_code", kind: "nic" },
  workers_male: { id: "f-workers_male", kind: "text" },
  workers_female: { id: "f-workers_female", kind: "text" },
  workers_other: { id: "f-workers_other", kind: "text", opt: true }
};

const STATES = [
  ["Andaman and Nicobar Islands", "AN", "35"],
  ["Andhra Pradesh", "AP", "37"],
  ["Arunachal Pradesh", "AR", "12"],
  ["Assam", "AS", "18"],
  ["Bihar", "BR", "10"],
  ["Chandigarh", "CH", "04"],
  ["Chhattisgarh", "CG", "22"],
  ["Dadra and Nagar Haveli and Daman and Diu", "DN", "26"],
  ["Delhi", "DL", "07"],
  ["Goa", "GA", "30"],
  ["Gujarat", "GJ", "24"],
  ["Haryana", "HR", "06"],
  ["Himachal Pradesh", "HP", "02"],
  ["Jammu and Kashmir", "JK", "01"],
  ["Jharkhand", "JH", "20"],
  ["Karnataka", "KA", "29"],
  ["Kerala", "KL", "32"],
  ["Ladakh", "LA", "38"],
  ["Lakshadweep", "LD", "31"],
  ["Madhya Pradesh", "MP", "23"],
  ["Maharashtra", "MH", "27"],
  ["Manipur", "MN", "14"],
  ["Meghalaya", "ML", "17"],
  ["Mizoram", "MZ", "15"],
  ["Nagaland", "NL", "13"],
  ["Odisha", "OD", "21"],
  ["Puducherry", "PY", "34"],
  ["Punjab", "PB", "03"],
  ["Rajasthan", "RJ", "08"],
  ["Sikkim", "SK", "11"],
  ["Tamil Nadu", "TN", "33"],
  ["Telangana", "TS", "36"],
  ["Tripura", "TR", "16"],
  ["Uttar Pradesh", "UP", "09"],
  ["Uttarakhand", "UK", "05"],
  ["West Bengal", "WB", "19"]
];


const DEMO = [
  ["aadhaar", "234567890124"],
  ["name", "Sunita Devi"],
  ["organisation_type", "Proprietary"],
  ["pan", "ABCDE1234F"],
  ["pan_name", "SUNITA DEVI"],
  ["pan_dob", "12/08/1986"],
  ["itr_filed", "No"],
  ["gstin", "No"],
  ["investment", "50000"],
  ["turnover", "300000"],
  ["business_name", "Sunita Catering"],
  ["mobile", "9876543210"],
  ["email", "sunita.catering@example.com"],
  ["social_category", "OBC"],
  ["gender", "Female"],
  ["divyang", "No"],
  ["address_flat", "12"],
  ["address_village", "Kalyan"],
  ["address_road", "Station Road"],
  ["address_city", "Kalyan"],
  ["pin", "421301"],
  ["state", "Maharashtra"],
  ["district", "Thane"],
  ["incorporation_date", "15/03/2024"],
  ["start_date", "15/03/2024"],
  ["bank_name", "State Bank of India"],
  ["ifsc", "DEMO0504020"],
  ["bank_account", "123456789012"],
  ["activity", "Services"],
  ["nic_code", "56210 Event catering"],
  ["workers_male", "0"],
  ["workers_female", "2"]
];

let epoch = 0;
let stage = 0; // 0: only Aadhaar shows, 1: PAN too, 2: the whole form (as on the real site)
let otpVerified = false;
let panVerified = false;
let finalOtpSent = false;
let generating = false;
let validating = false;
let validatingPan = false;
let submitting = false;
let certIssued = false;
let running = false;
const queue = [];

function reduced() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function pause(ms) {
  if (reduced() || ms <= 0) return Promise.resolve();
  return new Promise(function (resolve) { setTimeout(resolve, ms); });
}

function $(id) { return document.getElementById(id); }

// In PORTAL_MODE=browser the server's Chromium exposes udyamPortal; otherwise the chat page is the parent.
function post(msg) {
  if (typeof window.udyamPortal === "function") window.udyamPortal(msg);
  else parent.postMessage(msg, location.origin);
}
