/* Mock Udyam portal.
   Accepted messages: fill, action generate_otp, reset.
   generate_otp waits until fills already in the queue finish.
   demo:true types 123456 and verifies it. Nothing in a message can submit the form. */
"use strict";

const FIELD = {
  aadhaar: { id: "f-aadhaar", kind: "aadhaar" },
  name: { id: "f-name", kind: "text" },
  mobile: { id: "f-mobile", kind: "text" },
  organisation_type: { id: "f-organisation_type", kind: "select" },
  pan: { id: "f-pan", kind: "pan" },
  business_name: { id: "f-business_name", kind: "text" },
  address: { id: "f-address", kind: "text" },
  district: { id: "f-district", kind: "text" },
  state: { id: "f-state", kind: "select" },
  pin: { id: "f-pin", kind: "text" },
  start_date: { id: "f-start_date", kind: "text" },
  activity: { id: "f-activity", kind: "select" },
  nic_code: { id: "f-nic_code", kind: "text" },
  workers_male: { id: "f-workers_male", kind: "text" },
  workers_female: { id: "f-workers_female", kind: "text" },
  investment: { id: "f-investment", kind: "money" },
  turnover: { id: "f-turnover", kind: "money" },
  bank_account: { id: "f-bank_account", kind: "bank" },
  ifsc: { id: "f-ifsc", kind: "upper" }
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
  ["investment", "50000"],
  ["turnover", "300000"],
  ["business_name", "Sunita Home Tiffin Service"],
  ["mobile", "9876543210"],
  ["address", "12, Station Road, Kalyan"],
  ["pin", "421301"],
  ["state", "Maharashtra"],
  ["district", "Kalyan"],
  ["start_date", "01/06/2024"],
  ["bank_account", "123456789012"],
  ["ifsc", "SBIN0001234"],
  ["activity", "Services"],
  ["nic_code", "56210 Event catering / outdoor food"],
  ["workers_male", "0"],
  ["workers_female", "2"]
];

let epoch = 0;
let otpVerified = false;
let generating = false;
let validating = false;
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

function post(msg) {
  parent.postMessage(msg, location.origin);
}
